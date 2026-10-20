from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from ultraollama.power.config import Config
from ultraollama.power.eventlog import EventLog
from ultraollama.power.hub.frontdoor.app import create_app
from ultraollama.power.hub.frontdoor.server import build_server
from ultraollama.power.hub.runtime import Hub

from ..helpers import ThreadedServer, free_port
from ..helpers import wait_for as wait_for
from .fake_ollama import Recorder, make_fake_ollama


@dataclass
class FrontDoor:
    url: str
    hub: Hub
    app: Any
    recorder: Recorder
    server: ThreadedServer
    config: Config

    def run(self, coro: Any) -> Any:
        """Run a coroutine on the hub's event loop and return its result."""
        return asyncio.run_coroutine_threadsafe(coro, self.app.state.loop).result(timeout=5)

    def call(self, fn: Any) -> Any:
        async def run() -> Any:
            return fn()

        return self.run(run())


@pytest.fixture
def fake_ollama():
    app, rec = make_fake_ollama()
    server = ThreadedServer(app).start()
    yield server, rec
    server.stop()


@pytest.fixture
def make_config(tmp_path):
    def factory(ollama_url: str, **overrides: Any) -> Config:
        cfg = Config()
        cfg.config_dir = tmp_path
        cfg.ollama.url = ollama_url
        cfg.ollama.read_timeout = 10
        cfg.hub.port = free_port()
        for dotted, value in overrides.items():
            section, key = dotted.split("__")
            setattr(getattr(cfg, section), key, value)
        cfg.validate()
        return cfg

    return factory


@pytest.fixture
def frontdoor_factory(fake_ollama, make_config):
    servers: list[ThreadedServer] = []

    def factory(ollama_url: str | None = None, **overrides: Any) -> FrontDoor:
        upstream, rec = fake_ollama
        cfg = make_config(ollama_url or upstream.url, **overrides)
        events = EventLog(cfg.logs_dir, cfg.logging.file_max_bytes, cfg.logging.file_backups)
        hub = Hub(cfg, events=events)
        app = create_app(hub)
        hub_server = build_server(hub, app, own_logging=False)
        server = ThreadedServer(server=hub_server).start()
        servers.append(server)
        return FrontDoor(server.url, hub, app, rec, server, cfg)

    yield factory
    for s in servers:
        s.stop()
        assert not s.thread.is_alive(), "front door did not shut down"


@pytest.fixture
def frontdoor(frontdoor_factory) -> FrontDoor:
    return frontdoor_factory()


@pytest.fixture
def client():
    with httpx.Client(timeout=10, trust_env=False) as c:
        yield c
