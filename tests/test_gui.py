"""The admin GUI's server: loopback only, a token on every call, nothing for other sites or DNS rebinding."""

from __future__ import annotations

import json
import os
import stat
import sys
from collections import deque
from typing import Any

import httpx
import pytest

from ultraollama.common.ipc import AdminError
from ultraollama.gui import CSP, LINK_FILE, OPEN_FILE, Gui, build_server, read_link

from .helpers import ThreadedServer


class FakeAdmin:
    def __init__(self, name: str) -> None:
        self.name = name

    async def dispatch(self, cmd: str, args: dict[str, Any]) -> Any:
        if cmd == "fail":
            raise AdminError("no such device")
        return {"part": self.name, "cmd": cmd, "args": args}


@pytest.fixture
def served() -> Any:
    """A real server; the app is made once its port is known (the Host check needs it)."""
    app: dict[str, Any] = {}

    async def late(scope: Any, receive: Any, send: Any) -> None:
        await app["gui"](scope, receive, send)

    server = ThreadedServer(late, lifespan="off")
    gui = Gui(server.port, gate_admin=FakeAdmin("gate"), hub_admin=FakeAdmin("hub"), log_lines=deque(["a line"]))
    app["gui"] = gui.app()
    server.start()
    with httpx.Client(base_url=f"http://127.0.0.1:{server.port}", trust_env=False) as client:
        yield gui, client
    server.stop()


@pytest.fixture
def gui(served: Any) -> Gui:
    return served[0]


@pytest.fixture
def client(served: Any) -> httpx.Client:
    return served[1]


def api(client: httpx.Client, gui: Gui, body: Any, token: str | None = None, **headers: str) -> Any:
    headers.setdefault("Content-Type", "application/json")
    headers["Authorization"] = f"Bearer {gui.token if token is None else token}"
    return client.post("/api", content=json.dumps(body), headers=headers)


def test_calls_reach_the_part_they_name(client, gui):
    r = api(client, gui, {"part": "gate", "cmd": "devices.list", "args": {"x": 1}})
    assert r.status_code == 200
    assert r.json() == {"result": {"part": "gate", "cmd": "devices.list", "args": {"x": 1}}}
    assert api(client, gui, {"part": "hub", "cmd": "status"}).json()["result"]["part"] == "hub"
    assert api(client, gui, {"part": "gui", "cmd": "log"}).json()["result"] == ["a line"]
    assert api(client, gui, {"part": "gui", "cmd": "info"}).json()["result"] == {"gate": True, "hub": True}


def test_no_or_wrong_token_is_refused(client, gui):
    for token in ("wrong", gui.token[:-1], gui.token + "x"):
        assert api(client, gui, {"part": "gate", "cmd": "devices.list"}, token=token).status_code == 401
    assert client.post("/api", json={"part": "gate", "cmd": "devices.list"}).status_code == 401  # no header at all


def test_other_hosts_get_nothing_not_even_the_page(client, gui):
    """A DNS-rebinding page reaches 127.0.0.1 under its own name: the Host header gives it away."""
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 421
    assert api(client, gui, {"part": "gate", "cmd": "devices.list"}, Host="evil.example").status_code == 421
    assert client.get("/", headers={"Host": f"localhost:{gui.port}"}).status_code == 200


def test_only_json_bodies_and_small_ones(client, gui):
    ok = {"part": "gate", "cmd": "devices.list"}
    assert api(client, gui, ok, **{"Content-Type": "text/plain"}).status_code == 415
    big = {**ok, "args": {"x": "y" * 70_000}}
    assert api(client, gui, big).status_code == 413
    for bad in ([1], {"part": "gate"}, {"part": 1, "cmd": "x"}, {"part": "gate", "cmd": "x", "args": [1]}):
        assert api(client, gui, bad).status_code == 400


def test_admin_errors_and_missing_parts_are_400s(client, gui):
    r = api(client, gui, {"part": "gate", "cmd": "fail"})
    assert (r.status_code, r.json()) == (400, {"error": "no such device"})
    gui.hub_admin = None
    assert api(client, gui, {"part": "hub", "cmd": "status"}).status_code == 400
    assert api(client, gui, {"part": "gui", "cmd": "nope"}).status_code == 400


def test_pages_carry_a_strict_csp_and_no_cors(client, gui):
    for path in ("/", "/gui.js", "/gui.css", "/bg.svg", "/favicon.svg"):
        r = client.get(path)
        assert r.status_code == 200
        assert r.headers["content-security-policy"] == CSP
        assert r.headers["x-frame-options"] == "DENY"
        assert "access-control-allow-origin" not in r.headers
    assert "'unsafe-inline'" not in CSP and "script-src 'self'" in CSP
    assert api(client, gui, {"part": "gui", "cmd": "info"}).headers["cache-control"] == "no-store"


def test_qr_codes_are_svg(client, gui):
    svg = api(client, gui, {"part": "gui", "cmd": "qr", "args": {"text": "https://x/pair#t=1"}}).json()["result"]
    assert svg.lstrip().startswith("<?xml") or "<svg" in svg
    assert api(client, gui, {"part": "gui", "cmd": "qr", "args": {"text": ""}}).status_code == 400


def test_it_listens_on_loopback_only():
    gui = Gui(0)
    server, sock = build_server(gui)
    try:
        assert sock.getsockname()[0] == "127.0.0.1"
    finally:
        sock.close()


def test_the_link_files_are_owner_only_and_die_with_the_process(tmp_path):
    gui = Gui(11433)
    page = gui.write_link(tmp_path)
    assert page == tmp_path / OPEN_FILE
    assert read_link(tmp_path / LINK_FILE) == gui.url
    assert gui.url in page.read_text()
    if sys.platform != "win32":
        for name in (LINK_FILE, OPEN_FILE):
            assert stat.S_IMODE(os.stat(tmp_path / name).st_mode) == 0o600
    # Left behind by a `uo serve` that died: not a link to offer.
    (tmp_path / LINK_FILE).write_text(json.dumps({"url": gui.url, "pid": 2**22 + 12345}))
    assert read_link(tmp_path / LINK_FILE) is None
    assert read_link(tmp_path / "missing.json") is None


def test_gate_warnings_include_a_loopback_public_url():
    gui = Gui(11433, gate_admin=FakeAdmin("gate"))

    class Config:
        base_url = "https://127.0.0.1:8443"

    gui.gate_admin.config = Config()
    gui.gate_warnings = ["TLS: self-signed"]
    warnings = gui._gate_warnings()
    assert warnings[0] == "TLS: self-signed" and "gate.public_url is not set" in warnings[1]


def test_uo_gui_prints_the_running_link_or_how_to_start(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from ultraollama.__main__ import cli

    monkeypatch.setenv("ULTRAOLLAMA_CONFIG_DIR", str(tmp_path))
    r = CliRunner().invoke(cli, ["gui"])
    assert r.exit_code == 3 and "uo serve" in r.output
    gui = Gui(11433)
    gui.write_link(tmp_path / "run")  # as `uo serve` does; this test process stands in for it
    r = CliRunner().invoke(cli, ["gui", "--print"])
    assert r.exit_code == 0 and r.output.strip() == gui.url
