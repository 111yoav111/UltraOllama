"""``/app/pool``: a paired browser sees which models the pool can run for it, read-only."""

from __future__ import annotations

import json
from dataclasses import replace

import httpx

from ultraollama.gate.server import auth
from ultraollama.power.hub.frontdoor.app import device_pool_view

from .power.conftest import wait_for
from .test_pool_access import chat, pool  # noqa: F401 - fixture


def browser(url: str, token: str) -> httpx.Client:
    return httpx.Client(base_url=url, timeout=30, headers={"Cookie": f"{auth.SESSION_COOKIE}={token}"})


def test_a_browser_sees_the_models_it_may_use(pool):  # noqa: F811
    assert wait_for(lambda: bool(pool.hub.ollama.installed), 10)
    with browser(pool.gate_url, pool.token) as b:
        r = b.get("/app/pool")
        assert r.status_code == 200
        data = r.json()
        assert data["available"] is True and data["helpers_lending"] == 0
        assert {m["model"] for m in data["models"]} == {"small:1b", "big:70b"}
        assert all(m["runs"] for m in data["models"])
        device = pool.device
        pool.call(
            lambda: pool.state.update_device(device.id, limits=replace(device.limits, allowed_models=["small:1b"]))
        )
        assert [m["model"] for m in b.get("/app/pool").json()["models"]] == ["small:1b"]


def test_the_pool_view_needs_a_session_and_stays_inside_the_process(pool):  # noqa: F811
    assert httpx.get(pool.gate_url + "/app/pool", timeout=10).status_code == 401
    # Not for this machine's clients either: only the gate, in-process, can ask the hub.
    assert httpx.get(pool.hub_url + "/ultraollama/pool", timeout=10).status_code == 404


def test_devices_never_learn_about_the_helpers():
    data = {
        "pool": [{"label": "desk GPU 0 (RTX 4090)", "node": "abcd", "bytes": 24 * 10**9, "ram": 0}],
        "installed": [
            {
                "model": "big:70b",
                "size": 40 * 10**9,
                "type": "dense",
                "fits_hub_gpu": False,
                "fits_hub": False,
                "alone_tps": 1.2,
                "pooled_tps": 9.5,
                "pooled_on": ["desk GPU 0 (RTX 4090)"],
                "plan_error": "",
            }
        ],
    }
    view = device_pool_view(data, {"allow_split": True}, lambda m: "split")
    assert view["models"][0]["runs"] == "pooled across the helpers" and view["models"][0]["tokens_per_second"] == 9.5
    assert view["helpers_lending"] == 1 and "desk" not in json.dumps(view) and "abcd" not in json.dumps(view)
    # Without split rights a model that doesn't fit this PC isn't on offer at all.
    assert device_pool_view(data, {}, lambda m: "split")["models"] == []


def test_a_device_never_sees_helper_names(pool):  # noqa: F811
    import types

    hub = pool.hub
    hub.split.ps_entries = lambda: [
        {"name": "big:70b", "model": "big:70b", "size": 1, "ollamapower": {"engine": "split", "nodes": ["anna-pc"]}}
    ]
    r = httpx.get(pool.gate_url + "/api/ps", headers=pool.headers(), timeout=10)
    assert r.status_code == 200 and "anna-pc" not in r.text
    if hub.state is None:
        hub.state = types.SimpleNamespace(data={}, save_soon=lambda: None)
    hub.plans.too_big.add("huge:1t")
    hub.plans.local_refusal = lambda m: "anna-pc did not answer the tunnel test" if m == "huge:1t" else None
    r = httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(model="huge:1t", stream=False))
    assert r.status_code in (403, 503) and "anna-pc" not in r.text
