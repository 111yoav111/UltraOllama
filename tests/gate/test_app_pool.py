"""The gate alone has no pool: /app/pool says so instead of failing."""

from __future__ import annotations

import httpx

from ultraollama.gate.server import auth


def test_the_gate_alone_has_no_pool_to_show(gate):
    headers = {"Cookie": f"{auth.SESSION_COOKIE}={gate.token}"}
    r = httpx.get(gate.url + "/app/pool", headers=headers, timeout=10)
    assert r.status_code == 200 and r.json() == {"available": False}
