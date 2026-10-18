"""The gate forwards with the shared proxy (``common/proxy.py``).

Responses are passed through chunk by chunk (never buffered). Each forwarded
request is tracked as an ``ActiveStream`` so the owner can kill it; a stream
ends as soon as Ollama finishes, the client disconnects, or the stream is
killed (revoke / suspend / lockdown) - within one event-loop tick, even if the
client has stopped reading.

The gate faces the internet, so it uses the ``GATE`` header policy: an
allowlist. Only Content-Type and Accept go upstream (never Authorization,
Cookie, the CSRF header, X-Forwarded-* or hop-by-hop headers) and only
Content-Type comes back.
"""

from __future__ import annotations

import time
from typing import Any

from ...common.proxy import GATE, ClientGone, StreamKilled, open_upstream, race_kill, wait_for_disconnect
from ...common.proxy import ProxyStreamResponse as _ProxyStreamResponse
from ...common.proxy import build_upstream_headers as _build_upstream_headers

POLICY = GATE

__all__ = [
    "POLICY",
    "ClientGone",
    "ProxyStreamResponse",
    "StreamKilled",
    "build_upstream_headers",
    "monotonic_ms",
    "open_upstream",
    "race_kill",
    "wait_for_disconnect",
]


def build_upstream_headers(incoming: Any) -> dict[str, str]:
    return _build_upstream_headers(incoming, POLICY)


class ProxyStreamResponse(_ProxyStreamResponse):
    """The shared streaming response with the gate's header policy."""

    def __init__(self, upstream: Any, stream: Any, on_done: Any, **kwargs: Any) -> None:
        kwargs.setdefault("policy", POLICY)
        super().__init__(upstream, stream, on_done, **kwargs)


def monotonic_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)
