"""Test helpers both programs' tests share: a free port, polling, a real uvicorn server in a thread."""

from __future__ import annotations

import socket
import threading
import time
from typing import Any

import uvicorn


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class ThreadedServer:
    """Run an ASGI app (or a ready ``uvicorn.Server``) under real uvicorn in a background thread.

    ``uvicorn_options`` go to ``uvicorn.Config``; ``ssl_context`` serves HTTPS with it.
    """

    def __init__(
        self, app: Any = None, ssl_context: Any = None, server: uvicorn.Server | None = None, **uvicorn_options: Any
    ) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        if server is None:
            config = uvicorn.Config(app, **{"log_level": "warning", "lifespan": "on", **uvicorn_options})
            config.load()
            if ssl_context is not None:
                config.ssl = ssl_context
            server = uvicorn.Server(config)
        self.server = server
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True)

    def start(self) -> ThreadedServer:
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started:
            if time.time() > deadline or not self.thread.is_alive():
                raise RuntimeError("server failed to start")
            time.sleep(0.01)
        return self

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=10)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"
