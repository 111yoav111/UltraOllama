"""Regression: a device's token (bearer or browser session) never reaches Ollama."""

from __future__ import annotations

import json

from ultraollama.gate.server import auth

from .test_app_chat import pair_browser
from .test_proxy_stream import bearer


def _assert_clean(gate, token: str) -> None:
    sent = gate.recorder.last
    assert sent["path"] == "/api/chat"
    # The allowlist, plus what httpx sets on its own connection to Ollama.
    own = {"host", "content-length", "connection", "user-agent"}
    assert set(sent["headers"]) <= {"content-type", "accept", "accept-encoding", *own}
    assert sent["headers"]["user-agent"].startswith("python-httpx/")
    assert token not in json.dumps(sent)


def test_bearer_token_is_not_forwarded(gate, client):
    headers = {**bearer(gate.token), "Origin": "https://evil.example", "X-Forwarded-For": "1.2.3.4"}
    r = client.post(gate.url + "/api/chat", headers=headers, json={"model": "m", "stream": False})
    assert r.status_code == 200
    _assert_clean(gate, gate.token)


def test_session_cookie_and_csrf_are_not_forwarded(gate):
    browser, token, _ = pair_browser(gate)
    csrf = browser.get("/app/session").json()["csrf"]
    r = browser.post("/api/chat", headers={"X-OllamaGate-CSRF": csrf}, json={"model": "m", "stream": False})
    assert r.status_code == 200
    _assert_clean(gate, token)
    assert csrf not in json.dumps(gate.recorder.last) and auth.SESSION_COOKIE not in json.dumps(gate.recorder.last)
