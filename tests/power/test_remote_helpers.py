"""Helpers outside the LAN over Tailscale (experimental): paired only, secure tunnel, last resort in a plan."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from ultraollama.config import Config, ConfigError
from ultraollama.power.agent.client import AgentStopped
from ultraollama.power.files import load_token
from ultraollama.power.hub import control_server, remote
from ultraollama.power.hub.engines.split import SplitEngine
from ultraollama.power.hub.helper_pairing import parse_join
from ultraollama.power.hub.planner import GIB, Device, PlanError

from .test_control import Setup, hub_key, until  # noqa: F401 - fixture
from .test_helper_pairing import helper
from .test_planner import gpu, model


@pytest.mark.parametrize(
    "ip, place",
    [
        ("192.168.1.20", "lan"),
        ("10.1.2.3", "lan"),
        ("127.0.0.1", "lan"),
        ("fe80::1", "lan"),
        ("fd12:3456::1", "lan"),
        ("100.101.102.103", "tailnet"),
        ("fd7a:115c:a1e0::5", "tailnet"),
        ("::ffff:100.64.0.9", "tailnet"),
        ("203.0.113.5", "internet"),
        ("2001:db8::1", "internet"),
        ("not an ip", "internet"),
    ],
)
def test_where(ip, place):
    assert remote.where(ip) == place


def test_admission():
    assert remote.admission_problem("off", "internet", paired=False) == ""  # off: as before
    assert remote.admission_problem("tailscale", "lan", paired=False) == ""  # the LAN: as before
    assert remote.admission_problem("tailscale", "tailnet", paired=True) == ""
    assert "must be paired" in remote.admission_problem("tailscale", "tailnet", paired=False)
    assert "over Tailscale" in remote.admission_problem("tailscale", "internet", paired=True)


def test_config():
    cfg = Config()
    assert cfg.control.remote_helpers == "off"
    cfg.control.remote_helpers = "tailscale"
    cfg.validate()  # the default networks include Tailscale's
    cfg.control.allowed_networks = ["192.168.0.0/16", "100.64.0.0/10"]
    with pytest.raises(ConfigError, match="Tailscale's ranges"):
        cfg.validate()
    cfg.control.remote_helpers = "internet"
    with pytest.raises(ConfigError, match="remote_helpers must be one of"):
        cfg.validate()


@pytest.fixture
def from_tailnet(monkeypatch):
    """Every helper in the test appears to connect from a tailnet address."""
    monkeypatch.setattr(control_server, "where", lambda ip: "tailnet")


async def test_a_remote_helper_must_be_paired(tmp_path, hub_key, from_tailnet):  # noqa: F811
    s = Setup(tmp_path, hub_key, remote_helpers="tailscale")
    await s.start()
    try:
        with pytest.raises(AgentStopped, match="must be paired"):
            await s.agent("rig").run()  # the cluster token is for the LAN
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        s.run(helper(s, pairing=parse_join(window.code)))
        assert await until(lambda: s.node() is not None and s.node().connected)
        node = s.node()
        assert node.remote and node.summary()["remote"] and node.tunnel_mode == "secure"
        with pytest.raises(ValueError, match="stays secure"):
            s.hub.registry.set_tunnel_mode(node, "direct")
    finally:
        await s.close()


async def test_a_remote_helper_set_to_direct_on_the_lan_is_switched_to_secure(tmp_path, hub_key, from_tailnet):  # noqa: F811
    s = Setup(tmp_path, hub_key, remote_helpers="tailscale")
    await s.start()
    try:
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        agent = helper(s, pairing=parse_join(window.code))
        task = s.run(agent)
        assert await until(lambda: load_token(agent.config.env_path, environ={}) is not None)
        assert await until(lambda: s.node() is not None and s.node().connected)
        node = s.node()
        task.cancel()
        assert await until(lambda: not node.connected)
        node.remote = False
        s.hub.registry.set_tunnel_mode(node, "direct")  # chosen while it was on the LAN
        s.run(helper(s, token=load_token(agent.config.env_path, environ={})))  # same dir: the pin is kept
        assert await until(lambda: node.connected)
        assert node.remote and node.tunnel_mode == "secure"
    finally:
        await s.close()


async def test_internet_helpers_are_refused_whatever_allowed_networks_says(tmp_path, hub_key, monkeypatch):  # noqa: F811
    monkeypatch.setattr(control_server, "where", lambda ip: "internet")
    s = Setup(tmp_path, hub_key, remote_helpers="tailscale")
    await s.start()
    try:
        with pytest.raises(AgentStopped, match="over Tailscale"):
            await s.agent("far").run()
    finally:
        await s.close()


async def test_off_changes_nothing(tmp_path, hub_key, from_tailnet):  # noqa: F811
    s = Setup(tmp_path, hub_key)
    await s.start()
    try:
        s.run(s.agent())  # the cluster token, from a tailnet address, as OllamaPower allowed
        assert await until(lambda: s.node() is not None and s.node().connected)
        assert not s.node().remote
    finally:
        await s.close()


# ----- the plan: remote helpers are a last resort ---------------------------------------


def plan_with(lan_gb: float, remote_gb: float = 12.0):
    info = model(layers=10, layer_gb=1.0)
    hub = [gpu("hub", 2.0)]
    devices = [replace(gpu("remote", remote_gb, node="r"), remote=True)]
    leases = [SimpleNamespace(node=SimpleNamespace(node_id="r", remote=True))]
    if lan_gb:
        devices.append(gpu("lan", lan_gb, node="l"))
        leases.append(SimpleNamespace(node=SimpleNamespace(node_id="l", remote=False)))
    engine = SimpleNamespace(
        config=SimpleNamespace(planner=SimpleNamespace(memory_margin=0.0)),
        hub_ram=lambda free: Device("hub RAM", int(1.5 * GIB), device="CPU", ram=True),
    )
    session = SimpleNamespace(model="big", ctx=1024, leases=leases)
    plan = SplitEngine._plan(engine, session, info, hub, devices)
    return {p.device.node_id for p in plan.helpers}


def test_the_lan_is_used_when_it_holds_the_model():
    assert plan_with(lan_gb=12.0) == {"l"}  # the remote GPU is just as big, but costs a round trip per token


def test_a_remote_helper_takes_what_the_lan_cannot():
    assert plan_with(lan_gb=3.0) == {"l", "r"}
    assert plan_with(lan_gb=0) == {"r"}


def test_no_room_anywhere_is_still_an_error():
    with pytest.raises(PlanError, match="doesn't fit"):
        plan_with(lan_gb=1.0, remote_gb=1.0)
