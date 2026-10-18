"""The gate's in-process hop to the hub's front door: an httpx transport that calls the ASGI app directly.

When the gate and the hub run in one process (``ultraollama serve``), an
authenticated request goes straight into the front door's app instead of over
a loopback TCP connection: no extra socket, no second HTTP parse, and the hub
learns which device is asking (``DEVICE_SCOPE_KEY`` in the ASGI scope) so it
can apply that device's priority and model policy. Only code in this process
can put that key in a scope; uvicorn builds scopes from the wire and never
adds it.

httpx's own ``ASGITransport`` reads the whole response before returning it,
which would break streaming (a chat would arrive all at once) and kills (a
revoked device's stream must stop within a tick). This one streams: the app
runs as a task, each body message is handed over as it is sent, and closing
the response tells the app the client disconnected, exactly as a dropped
socket would.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Mapping
from typing import Any

import httpx
from starlette.types import ASGIApp, Message

from .aio import reap

DEVICE_SCOPE_KEY = "ultraollama.device"
# Body chunks in flight between the app and the gate; the app waits when the gate reads slowly.
QUEUE_SIZE = 64


class InProcessTransport(httpx.AsyncBaseTransport):
    def __init__(self, app: ASGIApp, client: tuple[str, int] = ("127.0.0.1", 0)) -> None:
        self.app = app
        self.client = client

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        device = request.extensions.get(DEVICE_SCOPE_KEY)
        scope: dict[str, Any] = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": request.method,
            "scheme": request.url.scheme,
            "path": request.url.path,
            "raw_path": request.url.raw_path.split(b"?", 1)[0],
            "query_string": request.url.query,
            "root_path": "",
            "headers": [(k.lower(), v) for k, v in request.headers.raw],
            "client": self.client,
            "server": (request.url.host, request.url.port or 80),
            "extensions": {},
        }
        if device is not None:
            scope[DEVICE_SCOPE_KEY] = device
        exchange = _Exchange(request)
        task = asyncio.ensure_future(self.app(scope, exchange.receive, exchange.send))
        started = asyncio.ensure_future(exchange.started.wait())
        try:
            await asyncio.wait({task, started}, return_when=asyncio.FIRST_COMPLETED)
        except BaseException:
            exchange.disconnect()
            await reap(task, started)
            raise
        if not exchange.started.is_set():
            await reap(started)
            exc = None if task.cancelled() else task.exception()
            if exc is not None:
                raise httpx.RemoteProtocolError(f"front door failed: {type(exc).__name__}") from exc
            raise httpx.RemoteProtocolError("front door ended without a response")
        await reap(started)
        return httpx.Response(
            exchange.status,
            headers=exchange.headers,
            stream=_Body(exchange, task),
            request=request,
        )


class _Exchange:
    """One request/response between the gate (the client side) and the app."""

    def __init__(self, request: httpx.Request) -> None:
        self.request = request
        self.started = asyncio.Event()
        self.status = 500
        self.headers: list[tuple[bytes, bytes]] = []
        self.body: asyncio.Queue[bytes | None] = asyncio.Queue(QUEUE_SIZE)
        self.gone = asyncio.Event()
        self._sent_request = False

    async def receive(self) -> Message:
        if not self._sent_request:
            self._sent_request = True
            body = b"".join([chunk async for chunk in self.request.stream])  # type: ignore[union-attr]
            return {"type": "http.request", "body": body, "more_body": False}
        await self.gone.wait()
        return {"type": "http.disconnect"}

    async def send(self, message: Message) -> None:
        if self.gone.is_set():
            raise OSError("client disconnected")  # what a dropped socket looks like to the app
        if message["type"] == "http.response.start":
            self.status = message["status"]
            self.headers = list(message.get("headers", []))
            self.started.set()
        elif message["type"] == "http.response.body":
            if message.get("body"):
                await self.body.put(message["body"])
            if not message.get("more_body", False):
                await self.body.put(None)

    def disconnect(self) -> None:
        self.gone.set()
        with contextlib.suppress(asyncio.QueueFull):
            self.body.put_nowait(None)  # wake a reader waiting for more


class _Body(httpx.AsyncByteStream):
    def __init__(self, exchange: _Exchange, task: asyncio.Future[Any]) -> None:
        self.exchange = exchange
        self.task = task

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while True:
            get = asyncio.ensure_future(self.exchange.body.get())
            await asyncio.wait({get, self.task}, return_when=asyncio.FIRST_COMPLETED)
            if get.done():
                chunk = get.result()
                if chunk is None:
                    return
                yield chunk
                continue
            await reap(get)
            # The app finished without ending the body: it failed mid-stream.
            while not self.exchange.body.empty():
                chunk = self.exchange.body.get_nowait()
                if chunk is None:
                    return
                yield chunk
            raise httpx.RemoteProtocolError("front door ended the response early")

    async def aclose(self) -> None:
        if not self.task.done():
            self.exchange.disconnect()
            # Give the app its chance to see the disconnect and clean up (stop Ollama), then make sure.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait({self.task}, timeout=5.0)
            await reap(self.task)


def device_extensions(device: Mapping[str, Any]) -> dict[str, Any]:
    """Request extensions that carry the authenticated device to the hub (in-process only)."""
    return {DEVICE_SCOPE_KEY: dict(device)}
