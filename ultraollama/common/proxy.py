"""Streaming forwarder to Ollama, shared by both doors.

Responses are passed through chunk by chunk, never buffered: NDJSON for
``/api/*``, SSE for ``/v1/*``, raw bytes for everything else. A stream ends as
soon as any of these happens:

* Ollama finishes the response,
* the client disconnects - the upstream request is closed, so Ollama stops
  generating, or
* the stream is killed (revoke, suspend, lockdown, shutdown) - within one
  event-loop tick, even if the client has stopped reading.

Which headers cross is a ``HeaderPolicy`` per door:

* ``LOOPBACK`` (the hub's front door on 127.0.0.1:11434) is a blocklist, so
  Ollama sees what a local client sent: Origin and the CORS preflight headers
  (Ollama's own CORS policy, OLLAMA_ORIGINS, still decides), Authorization and
  Content-Encoding (Ollama's Codex and cloud proxies need them), User-Agent.
* ``GATE`` (the internet-facing door) is an allowlist: only Content-Type and
  Accept go upstream and only Content-Type comes back. Its credentials (the
  bearer token, the session cookie, the CSRF header), Origin, X-Forwarded-*
  and anything else a remote client invents never reach Ollama or
  llama-server, and the gate's JSON body policy can't be sidestepped with a
  Content-Encoding.

Both policies also drop every gate credential header outright, so a token can
not leak even through the blocklist (defence in depth for the gate -> hub hop).

``GenerationTap`` watches the bytes going past for Ollama's final ``done``
chunk to record generation speed. It never stores content.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

import httpx
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from .aio import wait_for

log = logging.getLogger("ultraollama.proxy")

T = TypeVar("T")

# Hop-by-hop headers belong to one connection and are never forwarded (RFC 9110 7.6.1).
HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
# The gate's own credentials (see gate/server/auth.py): never forwarded by any policy.
GATE_CREDENTIAL_PREFIX = "x-ollamagate-"
# How long we try to deliver an in-band error before giving up on a client.
TRAILER_TIMEOUT = 1.0
# The tap only looks at lines up to this size. /api/generate's final chunk
# carries the whole token context (~7 bytes per token), so allow for 128k+ tokens.
MAX_TAP_LINE = 16 * 1024 * 1024


@dataclass(frozen=True)
class HeaderPolicy:
    """Which request and response headers cross a door.

    ``allow_*`` set: only those names cross (an allowlist). Empty: everything
    crosses except ``drop_*`` and names starting with one of ``drop_prefixes``.
    """

    name: str
    allow_request: frozenset[str] = frozenset()
    allow_response: frozenset[str] = frozenset()
    drop_request: frozenset[str] = frozenset()
    drop_response: frozenset[str] = frozenset()
    drop_prefixes: tuple[str, ...] = ()
    error_type: str = "ollamapower_error"  # the "type" of an OpenAI-shaped error

    def passes_request(self, name: str) -> bool:
        """``name`` is lower case."""
        return self._passes(name, self.allow_request, self.drop_request)

    def passes_response(self, name: str) -> bool:
        return self._passes(name, self.allow_response, self.drop_response)

    def _passes(self, name: str, allow: frozenset[str], drop: frozenset[str]) -> bool:
        if name.startswith(GATE_CREDENTIAL_PREFIX) or (self.drop_prefixes and name.startswith(self.drop_prefixes)):
            return False
        return name in allow if allow else name not in drop


# The hub's front door (loopback clients). Host and Content-Length are set by
# httpx for the upstream connection; cookies are dropped (Ollama doesn't use
# them and a browser would attach them unasked) and so are our own
# X-OllamaPower-* headers; Accept-Encoding is forced to identity so bodies
# stream through verbatim. Responses drop the headers the front door's own
# server sets (Content-Length is recomputed when a body is rewritten).
LOOPBACK = HeaderPolicy(
    name="loopback",
    drop_request=HOP_BY_HOP | {"host", "content-length", "cookie", "accept-encoding", "expect"},
    drop_response=HOP_BY_HOP | {"content-length", "date", "server", "set-cookie"},
    drop_prefixes=("x-ollamapower-",),
    error_type="ollamapower_error",
)
# The internet-facing gate: an allowlist both ways.
GATE = HeaderPolicy(
    name="gate",
    allow_request=frozenset({"content-type", "accept"}),
    allow_response=frozenset({"content-type"}),
    error_type="ollamagate",
)


class StreamLike(Protocol):
    """What the proxy needs from a door's stream record."""

    path: str
    bytes_out: int
    killed: asyncio.Event
    kill_reason: str


class Transform(Protocol):
    """Rewrites a response body on the way through (split mode's Ollama translation)."""

    content_type: str

    def feed(self, chunk: bytes) -> bytes: ...

    async def settle(self) -> None:
        """Anything to ask before ``finish`` (e.g. ``/api/generate``'s context tokens)."""

    def finish(self) -> bytes: ...


class StreamKilled(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ClientGone(Exception):
    pass


def build_upstream_headers(incoming: Mapping[str, str], policy: HeaderPolicy = LOOPBACK) -> dict[str, str]:
    """The request headers that go to Ollama.

    Blocklist: repeated headers joined, as HTTP allows. Allowlist: the first
    occurrence of each allowed name, as OllamaGate always did.
    """
    headers: dict[str, str] = {}
    for name, value in incoming.items():
        name = name.lower()
        if not policy.passes_request(name):
            continue
        if name in headers:
            if policy.allow_request:
                continue
            value = f"{headers[name]}, {value}"
        headers[name] = value
    # An uncompressed body can be streamed through verbatim.
    headers["accept-encoding"] = "identity"
    return headers


def response_headers(
    upstream: httpx.Response, policy: HeaderPolicy = LOOPBACK, keep_length: bool = False
) -> dict[str, str]:
    """Ollama's response headers for the client (repeated headers joined, as HTTP allows)."""
    out: dict[str, str] = {}
    for name, value in upstream.headers.multi_items():
        name = name.lower()
        if not (keep_length and name == "content-length") and not policy.passes_response(name):
            continue
        out[name] = f"{out[name]}, {value}" if name in out else value
    return out


def raw_response_headers(upstream: httpx.Response, policy: HeaderPolicy) -> list[tuple[bytes, bytes]]:
    """An allowlist's response headers as raw bytes, first occurrence only.

    Re-encoding httpx's decoded (possibly UTF-8 or comma-joined) values could
    fail or merge duplicate headers.
    """
    headers: list[tuple[bytes, bytes]] = []
    seen: set[bytes] = set()
    for key, value in upstream.headers.raw:
        name = key.lower()
        if name not in seen and policy.passes_response(name.decode("latin-1")):
            seen.add(name)
            headers.append((name, value))
    return headers


async def wait_for_disconnect(receive: Receive) -> None:
    """Return once the client has disconnected. The request body must already be consumed."""
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return


async def _reap(task: asyncio.Future[Any]) -> None:
    """Await a task we just cancelled, closing any response it still produced."""
    try:
        result = await task
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise  # we are being cancelled ourselves; don't swallow it
    except Exception:  # noqa: BLE001 - the task's own failure is irrelevant now
        pass
    else:
        if isinstance(result, httpx.Response):
            await result.aclose()


async def race_kill(work: Awaitable[T], stream: StreamLike, receive: Receive | None = None) -> T:
    """Run ``work`` but abort it if the stream is killed or (optionally) the client leaves."""
    work_task = asyncio.ensure_future(work)
    watchers = [asyncio.ensure_future(stream.killed.wait())]
    if receive is not None:
        watchers.append(asyncio.ensure_future(wait_for_disconnect(receive)))
    try:
        await asyncio.wait({work_task, *watchers}, return_when=asyncio.FIRST_COMPLETED)
    except BaseException:
        work_task.cancel()
        await _reap(work_task)
        raise
    finally:
        for w in watchers:
            w.cancel()
    if work_task.done():
        return work_task.result()
    work_task.cancel()
    await _reap(work_task)
    if stream.killed.is_set():
        raise StreamKilled(stream.kill_reason)
    raise ClientGone()


async def open_upstream(
    client: httpx.AsyncClient, request: httpx.Request, stream: StreamLike, receive: Receive
) -> httpx.Response:
    """Send ``request`` upstream, aborting if the stream is killed or the client leaves.

    Model loading can take a long time before the first byte arrives, so we
    must not wait blindly here.
    """
    return await race_kill(client.send(request, stream=True), stream, receive)


def error_body(path: str, message: str, error_type: str = LOOPBACK.error_type) -> dict[str, Any]:
    """Ollama's error shape for ``/api``, OpenAI's for ``/v1``."""
    if path.startswith("/v1/"):
        return {"error": {"message": message, "type": error_type, "param": None, "code": None}}
    return {"error": message}


def _error_trailer(content_type: str, path: str, message: str, error_type: str) -> bytes:
    """An in-band error for a stream whose status line has already been sent."""
    if "text/event-stream" in content_type:
        return b"data: " + json.dumps(error_body("/v1/", message, error_type)).encode() + b"\n\n"
    if "ndjson" in content_type:
        return json.dumps(error_body(path, message, error_type)).encode() + b"\n"
    return b""


@dataclass
class GenerationStats:
    """Timings Ollama reports in the final chunk of a native-API generation."""

    prompt_tokens: int = 0
    gen_tokens: int = 0
    prompt_tps: float = 0.0
    gen_tps: float = 0.0
    at: float = field(default_factory=time.time)


class GenerationTap:
    """Finds the ``"done": true`` object of a native-API response and reads its timings."""

    def __init__(self) -> None:
        self._buf = bytearray()
        self._overflow = False
        self.stats: GenerationStats | None = None

    def feed(self, chunk: bytes) -> None:
        start = 0
        while (end := chunk.find(b"\n", start)) != -1:
            if not self._overflow:
                if self._buf:
                    self._buf += chunk[start:end]
                    self._consider(bytes(self._buf))
                else:  # the usual case: a whole line in one chunk, no copy
                    self._consider(chunk[start:end])
            self._buf.clear()
            self._overflow = False
            start = end + 1
        if not self._overflow:
            self._buf += chunk[start:]
            if len(self._buf) > MAX_TAP_LINE:  # absurdly long line: skip it, don't hold it
                self._buf.clear()
                self._overflow = True

    def close(self) -> GenerationStats | None:
        if self._buf and not self._overflow:
            self._consider(bytes(self._buf))  # non-streaming replies have no trailing newline
        self._buf.clear()
        return self.stats

    def _consider(self, line: bytes) -> None:
        # Runs per token: every line says "done" (false until the last), so look for a true too
        # before paying for a JSON parse. The parse below still decides.
        if b'"done"' not in line or b"true" not in line:
            return
        try:
            obj = json.loads(line)
        except ValueError:
            return
        if not isinstance(obj, dict) or obj.get("done") is not True:
            return
        stats = GenerationStats(
            prompt_tokens=_count(obj.get("prompt_eval_count")), gen_tokens=_count(obj.get("eval_count"))
        )
        prompt_ns, gen_ns = _count(obj.get("prompt_eval_duration")), _count(obj.get("eval_duration"))
        if prompt_ns:
            stats.prompt_tps = stats.prompt_tokens / (prompt_ns / 1e9)
        if gen_ns:
            stats.gen_tps = stats.gen_tokens / (gen_ns / 1e9)
        self.stats = stats


def _count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


class ProxyStreamResponse(Response):
    """ASGI response that pipes an ``httpx`` streaming response to the client.

    Subclasses ``Response`` only so FastAPI passes it through untouched; the
    base initialiser is intentionally not used. ``on_done(outcome, status,
    bytes_out)`` runs exactly once, whatever happens.
    """

    def __init__(
        self,
        upstream: httpx.Response,
        stream: StreamLike,
        on_done: Callable[[str, int, int], None],
        *,
        policy: HeaderPolicy = LOOPBACK,
        on_chunk: Callable[[bytes], None] | None = None,
        tap: GenerationTap | None = None,
        transform: Transform | None = None,
        first: bytes = b"",
        chunks: AsyncIterator[bytes] | None = None,
        cors_origin: str | None = None,
    ) -> None:
        self.upstream = upstream
        self.stream = stream
        self.on_done = on_done
        self.policy = policy
        self.on_chunk = on_chunk  # sees every chunk sent (the gate's token counter)
        self.tap = tap
        self.transform = transform
        self.first = first  # already read from upstream (split mode waits for it before answering)
        self.chunks = chunks
        self.cors_origin = cors_origin  # split mode: we answer for Ollama, so we set its CORS headers
        self.background = None
        self.status_code = upstream.status_code
        self.content_type = transform.content_type if transform else upstream.headers.get("content-type", "")
        self.bytes_out = 0

    def _headers(self) -> list[tuple[bytes, bytes]]:
        if self.policy.allow_response and self.transform is None and self.cors_origin is None:
            return raw_response_headers(self.upstream, self.policy)
        headers = response_headers(self.upstream, self.policy)
        if self.transform is not None:
            headers["content-type"] = self.content_type
        if self.transform is not None or self.cors_origin is not None:
            # llama-server allows every origin; its CORS headers must never reach a browser.
            headers = {k: v for k, v in headers.items() if not k.startswith("access-control-")}
            if self.cors_origin:
                headers["access-control-allow-origin"] = self.cors_origin
                headers["vary"] = "Origin"
        return [(k.encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]

    async def _send_body(self, chunk: bytes, send: Send) -> None:
        if not chunk:
            return
        if self.tap is not None:
            self.tap.feed(chunk)
        if self.on_chunk is not None:
            self.on_chunk(chunk)
        self.bytes_out += len(chunk)
        self.stream.bytes_out += len(chunk)
        await send({"type": "http.response.body", "body": chunk, "more_body": True})

    async def _pump(self, send: Send) -> str:
        """Copy the body. Returns "complete" or "upstream_error"."""
        try:
            source = self.chunks if self.chunks is not None else self.upstream.aiter_raw()
            if self.first:
                await self._send_body(self.transform.feed(self.first) if self.transform else self.first, send)
            async for chunk in source:
                await self._send_body(self.transform.feed(chunk) if self.transform else chunk, send)
            if self.transform is not None:
                await self.transform.settle()
                await self._send_body(self.transform.finish(), send)
        except httpx.HTTPError as exc:
            log.warning("upstream stream error: %s", type(exc).__name__)
            await self._end_with_error("upstream error", send)
            return "upstream_error"
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return "complete"

    async def _end_with_error(self, message: str, send: Send) -> None:
        """Tell a streaming client why the stream ended, then end it.

        Bodies that are not line-delimited streams get no terminator, so the
        connection is aborted and the client sees a truncated response rather
        than a clean-looking but incomplete one. A client that has stopped
        reading gets TRAILER_TIMEOUT seconds before we give up on it.
        """
        trailer = _error_trailer(self.content_type, self.stream.path, message, self.policy.error_type)
        if not trailer:
            return

        async def deliver() -> None:
            await send({"type": "http.response.body", "body": trailer, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        try:
            await wait_for(deliver(), TRAILER_TIMEOUT)
        except (TimeoutError, OSError):
            pass

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        outcome = "client_disconnect"
        try:
            await send({"type": "http.response.start", "status": self.status_code, "headers": self._headers()})
            pump = asyncio.ensure_future(self._pump(send))
            gone = asyncio.ensure_future(wait_for_disconnect(receive))
            kill = asyncio.ensure_future(self.stream.killed.wait())
            try:
                await asyncio.wait({pump, gone, kill}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in (pump, gone, kill):
                    task.cancel()
                await asyncio.gather(pump, gone, kill, return_exceptions=True)

            if pump.done() and not pump.cancelled():
                exc = pump.exception()
                if exc is None:
                    outcome = pump.result()
                else:
                    log.error("stream pump failed: %s", type(exc).__name__)
                    outcome = "error"
            elif kill.done() and not kill.cancelled():
                outcome = "killed"
                # Stop Ollama first, then (best effort) tell the client why.
                await self.upstream.aclose()
                await self._end_with_error(f"stream terminated: {self.stream.kill_reason}", send)
        finally:
            try:
                await self.upstream.aclose()
            finally:
                self.on_done(outcome, self.status_code, self.bytes_out)
