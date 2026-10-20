"""Pool-aware device policy: model classes, split mode for trusted devices only."""

from __future__ import annotations

from dataclasses import replace

import httpx
import pytest

from ultraollama.config import Config, ConfigError, load_config
from ultraollama.gate.admin.ipc import AdminError
from ultraollama.gate.admin.service import Admin
from ultraollama.gate.server.policy import model_allowed
from ultraollama.gate.state import DeviceLimits, State
from ultraollama.power.hub.frontdoor.app import device_may
from ultraollama.power.hub.plans import SplitSpec

from .test_pool_access import chat, pool  # noqa: F401 - fixture


def set_limits(pool, **changes):  # noqa: F811
    device = pool.device
    pool.call(lambda: pool.state.update_device(device.id, limits=replace(device.limits, **changes)))


def make_split(pool, model: str, ollama_can: bool = True):  # noqa: F811
    """Make the hub treat ``model`` as one it runs in split mode (no real helpers needed)."""
    plans = pool.hub.plans
    route, kind, refusal = plans.route, plans.kind, plans.local_refusal
    plans.route = lambda m: SplitSpec(ctx=512) if m == model else route(m)
    plans.kind = lambda m: "split" if m == model else kind(m)
    plans.local_refusal = lambda m: (None if ollama_can else "too big for this PC") if m == model else refusal(m)


def post(pool, model: str):  # noqa: F811
    return httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(model=model, stream=False))


def tags(pool) -> list[str]:  # noqa: F811
    r = httpx.get(pool.gate_url + "/api/tags", headers=pool.headers(), timeout=10)
    assert r.status_code == 200
    return [m["name"] for m in r.json()["models"]]


# ----- the rules -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "allowed, allow_split, model, kind, ok",
    [
        ([], False, "a", "hub", True),
        ([], False, "a", "split", False),  # split mode is for trusted devices
        ([], True, "a", "split", True),
        (["a"], True, "a:latest", "split", True),  # a name works whatever the engine
        (["b"], True, "a", "hub", False),
        (["@hub"], False, "a", "hub", True),
        (["@hub"], True, "a", "split", False),
        (["@split"], True, "a", "split", True),
        (["@split"], True, "a", "hub", False),
        (["@SPLIT", "@hub"], True, "a", "split", True),
    ],
)
def test_device_may(allowed, allow_split, model, kind, ok):
    assert device_may({"allowed_models": allowed, "allow_split": allow_split}, model, kind) is ok


def test_without_a_hub_ollama_serves_everything_so_classes_mean_that():
    hub_only, split_only, named = (DeviceLimits(allowed_models=x) for x in (["@hub"], ["@split"], ["x", "@split"]))
    assert model_allowed(hub_only, "anything") and not model_allowed(split_only, "anything")
    assert model_allowed(named, "x") and not model_allowed(named, "y")
    # In one process with the hub, the gate lets class lists through and the hub decides.
    assert model_allowed(split_only, "anything", hub_decides=True)
    assert not model_allowed(DeviceLimits(allowed_models=["x"]), "y", hub_decides=True)  # names stay strict


def test_classes_are_validated(tmp_path):
    with pytest.raises(ConfigError, match="unknown class"):
        _load(tmp_path, '[limits]\nallowed_models = ["@gpu"]\n')
    admin = Admin(State(), Config(), None)
    from ultraollama.gate.server import auth

    d = admin.state.add_device(name="p", token_hash=auth.hash_token("t" * 40), token_prefix="tttt", paired_via="t")
    with pytest.raises(AdminError, match="unknown class"):
        admin.set_limits(d.id, allowed_models="@gpu")
    assert admin.set_limits(d.id, allowed_models="@hub, llama3", allow_split="yes")["limits"]["allow_split"] is True


def _load(tmp_path, text):
    p = tmp_path / "c.toml"
    p.write_text(text)
    return load_config(p, env={})


# ----- through the gate and the hub ----------------------------------------------------


def test_split_models_are_for_trusted_devices_and_ollama_serves_the_rest(pool):  # noqa: F811
    make_split(pool, "big:70b", ollama_can=True)
    before = len(pool.recorder.requests)
    r = post(pool, "big:70b")
    assert r.status_code == 200  # not trusted with split mode: Ollama serves it instead
    assert any(x["path"] == "/api/chat" for x in pool.recorder.requests[before:])


def test_a_model_only_split_mode_can_run_is_refused_without_split_rights(pool):  # noqa: F811
    make_split(pool, "big:70b", ollama_can=False)
    r = post(pool, "big:70b")
    assert r.status_code == 403 and "--allow-split" in r.json()["error"]
    assert "big:70b" not in tags(pool) and "small:1b" in tags(pool)
    set_limits(pool, allow_split=True)
    assert "big:70b" in tags(pool)


def test_classes_through_the_hub(pool):  # noqa: F811
    make_split(pool, "big:70b", ollama_can=False)
    set_limits(pool, allowed_models=["@split"], allow_split=True)
    assert tags(pool) == ["big:70b"]
    assert post(pool, "small:1b").status_code == 403  # runs on the hub alone: not in @split
    set_limits(pool, allowed_models=["@hub"])
    assert tags(pool) == ["small:1b"]
    assert post(pool, "small:1b").status_code == 200
    show = httpx.post(pool.gate_url + "/api/show", headers=pool.headers(), json={"model": "big:70b"}, timeout=10)
    assert show.status_code == 403


def test_an_untrusted_device_never_stops_someone_elses_split_session(pool):  # noqa: F811
    make_split(pool, "big:70b", ollama_can=True)
    pool.hub.split.holds = lambda m: m == "big:70b"
    stopped = []
    pool.hub.split.stop = lambda *a, **k: stopped.append(a)  # would give the GPUs back to Ollama
    r = post(pool, "big:70b")
    assert r.status_code == 403 and not stopped


@pytest.mark.parametrize("spelling", ["big:70b", "BIG:70b", "library/big:70b", "registry.ollama.ai/library/big:70b"])
def test_another_spelling_of_a_model_is_the_same_model(pool, spelling):  # noqa: F811
    """A model only split mode can run is refused to a device without split rights, however it is spelled."""
    import types

    hub = pool.hub
    if hub.state is None:
        hub.state = types.SimpleNamespace(data={}, save_soon=lambda: None)
    hub.plans.too_big.add("big:70b")
    before = len(pool.recorder.requests)
    r = post(pool, spelling)
    assert r.status_code in (403, 503), r.text
    assert not [x for x in pool.recorder.requests[before:] if x["path"] == "/api/chat"]  # Ollama never asked
