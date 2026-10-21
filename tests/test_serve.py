"""``ultraollama serve`` as a real process: both doors come up, and one Ctrl+C stops both."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from .helpers import ThreadedServer, free_port, wait_for
from .power.fake_ollama import make_fake_ollama


@pytest.fixture
def fake_ollama():
    app, rec = make_fake_ollama()
    server = ThreadedServer(app).start()
    yield server
    server.stop()


def _answers(url: str) -> bool:
    try:
        httpx.get(url, timeout=1, verify=False)
        return True
    except httpx.HTTPError:
        return False


@pytest.mark.skipif(sys.platform == "win32", reason="sends SIGINT")
# The defaults (TLS and the control plane on) too: the gate's TLS startup once broke the hub's plain listeners.
@pytest.mark.parametrize("tls", [False, True])
def test_serve_runs_the_hub_and_the_gate_in_one_process(tmp_path: Path, fake_ollama, tls: bool):
    hub_port, gate_port, gui_port = free_port(), free_port(), free_port()
    gui = f"[gui]\nport = {gui_port}\nopen_browser = false\n" if tls else "[gui]\nenabled = false\n"
    control = f'[control]\nhost = "127.0.0.1"\nport = {free_port()}\n' if tls else "[control]\nenabled = false\n"
    (tmp_path / "config.toml").write_text(
        f'[ollama]\nurl = "{fake_ollama.url}"\n'
        f"[hub]\nport = {hub_port}\n"
        f"{control}"
        f"[gate]\nenabled = true\nport = {gate_port}\n"
        f'[tls]\nmode = "{"self-signed" if tls else "off"}"\n'
        f"{gui}"
    )
    env = {**os.environ, "ULTRAOLLAMA_CONFIG_DIR": str(tmp_path)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "ultraollama", "serve", "--no-tui", "--allow-root"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        hub, gate = f"http://127.0.0.1:{hub_port}", f"http{'s' if tls else ''}://127.0.0.1:{gate_port}"
        up = wait_for(lambda: _answers(hub + "/api/version") and _answers(gate + "/me"), 45)  # cold runners are slow
        assert up, "doors not up"
        assert httpx.get(hub + "/api/tags", timeout=5).status_code == 200  # this machine's clients
        assert httpx.get(gate + "/api/tags", timeout=5, verify=False).status_code == 401  # devices need a token
        link = tmp_path / "run" / "gui.json"
        if tls:  # the admin GUI: its page for anyone here, its API only with the link's token
            gui_url = f"http://127.0.0.1:{gui_port}"
            assert httpx.get(gui_url + "/", timeout=5).status_code == 200
            call = {"part": "hub", "cmd": "status"}
            assert httpx.post(gui_url + "/api", json=call, timeout=5).status_code == 401
            token = json.loads(link.read_text())["url"].split("#k=")[1]
            r = httpx.post(gui_url + "/api", json=call, headers={"Authorization": "Bearer " + token}, timeout=5)
            assert r.status_code == 200 and r.json()["result"]["frontdoor"]["url"] == hub
        else:
            assert not link.exists()
        proc.send_signal(signal.SIGINT)
        start = time.monotonic()
        out, _ = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert time.monotonic() - start < 20
    assert "front door" in out and "UltraOllama gate listening" in out and "forwards in-process to the hub" in out
    assert not _answers(hub + "/api/version") and not _answers(gate + "/me")
    assert not (tmp_path / "run" / "gui.json").exists()  # the link dies with the process


def test_a_crashed_server_is_reported_not_a_quiet_exit(tmp_path: Path, fake_ollama, monkeypatch, capsys):
    import typer

    from ultraollama import serve
    from ultraollama.power.hub.frontdoor.server import HubServer

    async def crash(self, sockets=None):
        raise ValueError("boom")

    monkeypatch.setattr(HubServer, "startup", crash)
    config = tmp_path / "config.toml"
    config.write_text(
        f'[ollama]\nurl = "{fake_ollama.url}"\n[hub]\nport = {free_port()}\n[control]\nenabled = false\n'
        "[gui]\nenabled = false\n"
    )
    monkeypatch.setenv("ULTRAOLLAMA_CONFIG_DIR", str(tmp_path))
    with pytest.raises(typer.Exit) as exit_:
        serve.serve(config, gate=False, no_tui=True, allow_root=True)
    assert exit_.value.exit_code == 1
    assert "ValueError: boom" in capsys.readouterr().err
