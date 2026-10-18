"""The hub's front door forwards with the shared proxy (``common/proxy.py``).

Its clients are on loopback, so it uses the ``LOOPBACK`` header policy: a
blocklist, so Ollama sees what a local client sent.
"""

from __future__ import annotations

from ....common.proxy import (
    LOOPBACK,
    MAX_TAP_LINE,
    ClientGone,
    GenerationTap,
    ProxyStreamResponse,
    StreamKilled,
    Transform,
    build_upstream_headers,
    error_body,
    open_upstream,
    race_kill,
    response_headers,
    wait_for_disconnect,
)

POLICY = LOOPBACK

__all__ = [
    "MAX_TAP_LINE",
    "POLICY",
    "ClientGone",
    "GenerationTap",
    "ProxyStreamResponse",
    "StreamKilled",
    "Transform",
    "build_upstream_headers",
    "error_body",
    "open_upstream",
    "race_kill",
    "response_headers",
    "wait_for_disconnect",
]
