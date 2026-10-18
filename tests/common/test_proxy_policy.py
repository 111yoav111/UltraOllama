"""Which headers each door forwards: a device's credentials never reach Ollama or llama-server."""

from __future__ import annotations

import httpx
from starlette.datastructures import Headers

from ultraollama.common.proxy import GATE, LOOPBACK, build_upstream_headers, raw_response_headers, response_headers

TOKEN = "og_device-token-that-must-stay-at-the-door"
FROM_A_DEVICE = Headers(
    raw=[
        (b"authorization", f"Bearer {TOKEN}".encode()),
        (b"cookie", f"__Host-og_session={TOKEN}".encode()),
        (b"x-ollamagate-csrf", b"csrf-for-" + TOKEN.encode()),
        (b"origin", b"https://gate.example"),
        (b"x-forwarded-for", b"203.0.113.9"),
        (b"content-encoding", b"gzip"),
        (b"content-type", b"application/json"),
        (b"content-type", b"text/plain"),
        (b"accept", b"application/x-ndjson"),
        (b"user-agent", b"phone"),
        (b"connection", b"keep-alive"),
    ]
)


def _leaks(headers: dict[str, str]) -> bool:
    return any(TOKEN in value for value in headers.values())


def test_gate_forwards_only_its_allowlist():
    out = build_upstream_headers(FROM_A_DEVICE, GATE)
    # First occurrence only, as OllamaGate always forwarded.
    assert out == {"content-type": "application/json", "accept": "application/x-ndjson", "accept-encoding": "identity"}
    assert not _leaks(out)


def test_loopback_blocklist_still_drops_every_gate_credential_but_authorization():
    out = build_upstream_headers(FROM_A_DEVICE, LOOPBACK)
    assert "cookie" not in out and "x-ollamagate-csrf" not in out and "connection" not in out
    # A loopback client's own Authorization reaches Ollama (its cloud models need it); the gate
    # never hands a device's bearer token on, because its allowlist drops it first.
    assert out["authorization"] == f"Bearer {TOKEN}"
    assert out["content-type"] == "application/json, text/plain" and out["origin"] == "https://gate.example"
    assert not _leaks(build_upstream_headers(build_upstream_headers(FROM_A_DEVICE, GATE), LOOPBACK))


def test_response_header_policies():
    upstream = httpx.Response(
        200,
        headers=[
            (b"content-type", b"application/json"),
            (b"set-cookie", b"a=b"),
            (b"x-ollamagate-csrf", b"x"),
            (b"x-ollamapower-engine", b"split"),
            (b"server", b"ollama"),
            (b"x-request-id", b"1"),
        ],
    )
    assert raw_response_headers(upstream, GATE) == [(b"content-type", b"application/json")]
    assert response_headers(upstream, LOOPBACK) == {"content-type": "application/json", "x-request-id": "1"}
