"""Remote access to pooled models: a paired device goes through the gate, in-process, into the hub.

The gate and the hub run on one event loop in one thread, as ``ultraollama serve`` runs them.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from ultraollama.common.inproc import InProcessTransport
from ultraollama.config import Config
from ultraollama.gate.server import auth
from ultraollama.gate.server.app import create_app as create_gate_app
from ultraollama.gate.server.runner import build_server as build_gate_server
from ultraollama.gate.state import DeviceLimits, State
from ultraollama.power.eventlog import EventLog
from ultraollama.power.hub.frontdoor.app import create_app as create_hub_app
from ultraollama.power.hub.frontdoor.server import build_server as build_hub_server
from ultraollama.power.hub.runtime import Hub
from ultraollama.power.scheduling.task_pool import TaskPriority

from .power.conftest import ThreadedServer, free_port, wait_for
from .power.fake_ollama import make_fake_ollama

TOKEN_HEADER = "Authorization"


@dataclass
class Pool:
    gate_url: str
    hub_url: str
    hub: Hub
    state: State
    token: str
    device: Any
    recorder: Any
    loop: asyncio.AbstractEventLoop

    def call(self, fn: Any) -> Any:
        async def run() -> Any:
            return fn()

        return asyncio.run_coroutine_threadsafe(run(), self.loop).result(timeout=5)

    def headers(self) -> dict[str, str]:
        return {TOKEN_HEADER: f"Bearer {self.token}"}


def _listen() -> socket.socket:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


@pytest.fixture
def pool(tmp_path):
    ollama_app, rec = make_fake_ollama()
    ollama = ThreadedServer(ollama_app).start()
    cfg = Config(config_dir=tmp_path)
    cfg.ollama.url = ollama.url
    cfg.ollama.read_timeout = 10
    cfg.hub.port = free_port()
    cfg.control.enabled = False
    cfg.tls.mode = "off"
    cfg.validate()
    hub = Hub(cfg, events=EventLog(cfg.logs_dir, cfg.logging.file_max_bytes, cfg.logging.file_backups))
    hub_app = create_hub_app(hub)
    hub_server = build_hub_server(hub, hub_app, own_logging=False)
    state = State(bans=hub.bans)
    token = auth.new_device_token()
    limits = DeviceLimits.from_config(cfg.limits)
    limits.priority = "high"
    device = state.add_device(
        name="phone",
        token_hash=auth.hash_token(token),
        token_prefix=auth.display_prefix(token),
        paired_via="test",
        limits=limits,
    )
    gate_app = create_gate_app(cfg, state, fingerprint="ab" * 32, upstream_transport=InProcessTransport(hub_app))
    gate_server = build_gate_server(cfg, gate_app, state, None)
    gate_server.config.log_level = "warning"
    hub_sock, gate_sock = _listen(), _listen()
    hub_sock.close()  # the hub binds its configured port itself
    loop = asyncio.new_event_loop()

    async def both() -> None:
        await asyncio.gather(hub_server.serve(sockets=[_bound(cfg.hub.port)]), gate_server.serve(sockets=[gate_sock]))

    thread = threading.Thread(target=loop.run_until_complete, args=(both(),), daemon=True)
    thread.start()
    assert wait_for(lambda: hub_server.started and gate_server.started, 10), "servers did not start"
    yield Pool(
        f"http://127.0.0.1:{gate_sock.getsockname()[1]}",
        cfg.frontdoor_url,
        hub,
        state,
        token,
        device,
        rec,
        loop,
    )
    hub_server.should_exit = gate_server.should_exit = True
    thread.join(timeout=10)
    assert not thread.is_alive(), "servers did not shut down"
    ollama.stop()


def _bound(port: int) -> socket.socket:
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    return sock


def chat(**extra: Any) -> dict[str, Any]:
    return {"model": "m", "messages": [{"role": "user", "content": "hi"}], **extra}


def test_a_paired_device_reaches_ollama_through_the_hub(pool):
    r = httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(fake_chunks=3), timeout=10)
    assert r.status_code == 200
    lines = [json.loads(x) for x in r.text.splitlines()]
    assert lines[-1]["done"] is True
    sent = pool.recorder.requests[-1]
    assert sent["path"] == "/api/chat"
    # Neither the device's token nor anything else of the gate's crossed into Ollama.
    assert pool.token not in json.dumps(sent) and "authorization" not in sent["headers"]
    assert not any(h.startswith("x-ollamagate") for h in sent["headers"])


def test_the_hub_sees_the_device_and_its_priority(pool):
    seen: list[tuple[TaskPriority, str]] = []

    def watch() -> None:
        seen.extend((s.priority, s.device) for s in pool.hub.streams.values())

    with httpx.stream(
        "POST",
        pool.gate_url + "/api/chat",
        headers=pool.headers(),
        json=chat(fake_chunks=5, fake_delay=0.2),
        timeout=10,
    ) as r:
        assert r.status_code == 200
        lines = r.iter_lines()
        next(lines)  # streaming: the first line arrives before the rest exist
        assert wait_for(lambda: pool.call(watch) is None and bool(seen), 3)
        list(lines)
    assert (TaskPriority.HIGH, pool.device.id) in seen


def test_revoking_a_device_stops_its_stream_at_ollama(pool):
    aborted = pool.recorder.streams_aborted
    with httpx.stream(
        "POST",
        pool.gate_url + "/api/chat",
        headers=pool.headers(),
        json=chat(fake_chunks=50, fake_delay=0.1),
        timeout=10,
    ) as r:
        lines = r.iter_lines()
        next(lines)
        pool.call(lambda: pool.state.revoke_device(pool.device.id))
        rest = [x for x in lines if x]
    assert json.loads(rest[-1]) == {"error": "stream terminated: revoked"}
    # The kill crossed the in-process hop: the hub closed its request and Ollama stopped generating.
    assert wait_for(lambda: pool.recorder.streams_aborted > aborted, 5)
    assert wait_for(lambda: not pool.hub.streams, 5)


def test_outside_the_gate_needs_a_token_and_the_front_door_keeps_its_host_check(pool):
    assert httpx.post(pool.gate_url + "/api/chat", json=chat(), timeout=10).status_code == 401
    # A DNS-rebinding page can't use the loopback front door either.
    r = httpx.get(pool.hub_url + "/api/tags", headers={"Host": "evil.example"}, timeout=10)
    assert r.status_code == 403
    assert httpx.get(pool.hub_url + "/api/tags", timeout=10).status_code == 200


def test_one_ban_list_for_the_gate_and_the_control_plane(pool):
    ban = pool.call(lambda: pool.state.bans.ban("203.0.113.7", "manual", None))
    assert pool.hub.bans.banned("203.0.113.7") is ban


def test_a_slow_reader_does_not_stall_other_devices(pool):
    # One device reading slowly fills the in-process queue; another device's request still flows.
    other_token = auth.new_device_token()
    pool.call(
        lambda: pool.state.add_device(
            name="laptop",
            token_hash=auth.hash_token(other_token),
            token_prefix=auth.display_prefix(other_token),
            paired_via="test",
            limits=DeviceLimits.from_config(Config().limits),
        )
    )
    with httpx.stream(
        "POST", pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(fake_chunks=200), timeout=10
    ) as slow:
        next(slow.iter_lines())
        start = time.monotonic()
        r = httpx.post(
            pool.gate_url + "/api/chat",
            headers={TOKEN_HEADER: f"Bearer {other_token}"},
            json=chat(stream=False),
            timeout=10,
        )
        assert r.status_code == 200 and time.monotonic() - start < 5


class _Channel:
    closed = False


def test_lockdown_cuts_devices_and_pauses_lending(pool):
    from ultraollama.gate.admin.service import Admin
    from ultraollama.power.hub.nodes import Node
    from ultraollama.serve import link_lockdown

    link_lockdown(pool.state, pool.hub)
    node = Node(node_id="n1", name="desk", channel=_Channel(), lend_state="lending")
    pool.call(lambda: pool.hub.registry.nodes.__setitem__("n1", node))
    admin = Admin(pool.state, Config(), None)
    pool.call(lambda: admin.set_lockdown(True))
    assert wait_for(lambda: node.status == "paused", 3)
    r = httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(), timeout=10)
    assert r.status_code == 503
    pool.call(lambda: admin.set_lockdown(False))
    assert wait_for(lambda: node.status == "lending", 3)
    assert httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(), timeout=10).status_code == 200
