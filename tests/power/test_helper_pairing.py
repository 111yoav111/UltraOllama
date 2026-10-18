"""Pairing helpers the gate's way: a one-time code or link instead of the cluster token."""

from __future__ import annotations

import pytest

from ultraollama.power.agent.client import AgentClient, AgentStopped
from ultraollama.power.agent.config import AgentConfig
from ultraollama.power.agent.pinning import KnownHubs
from ultraollama.power.core.encrypt_layer import public_key_fingerprint
from ultraollama.power.files import load_token
from ultraollama.power.hub.helper_pairing import (
    HelperPairing,
    JoinInfo,
    PairingError,
    make_link,
    parse_join,
    proof,
)

from .test_control import TOKEN, FakeTelemetry, Setup, hub_key, until  # noqa: F401 - fixture


def helper(
    s: Setup, name: str = "desk", token: str = "", pairing: JoinInfo | None = None, pin: str = ""
) -> AgentClient:
    cfg = AgentConfig(config_dir=s.tmp / name)
    cfg.llamacpp.auto_install = False
    cfg.agent.name = name
    cfg.hub.fingerprint = pin
    return AgentClient(cfg, token, "127.0.0.1", s.hub.control.port, telemetry=FakeTelemetry(), pairing=pairing)


def fingerprint(key) -> str:
    return public_key_fingerprint(key.public_key())


async def test_a_code_pairs_a_helper_which_then_keeps_its_own_token(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key, allow_cluster_token=False)
    await s.start()
    try:
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        agent = helper(s, pairing=parse_join(f"{window.code[:5]}-{window.code[5:].lower()}"))  # as typed
        task = s.run(agent)
        assert await until(lambda: load_token(agent.config.env_path, environ={}) is not None)
        assert await until(lambda: s.node() is not None and s.node().connected)
        token = load_token(agent.config.env_path, environ={})
        assert token and token.startswith("uh_") and token != TOKEN
        assert KnownHubs(agent.config.known_hub_path).get(agent.hub_key) == fingerprint(hub_key)
        assert s.hub.control.pairing.window is None  # used up
        task.cancel()
        assert await until(lambda: not s.node().connected)
        # Next time it logs in with its own token; the shared one is switched off on this hub.
        again = helper(s, token=token)
        s.run(again)
        assert await until(lambda: s.node().connected)
    finally:
        await s.close()


async def test_a_link_pins_the_key_up_front(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key)
    await s.start()
    try:
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        link = make_link("127.0.0.1", s.hub.control.port, fingerprint(hub_key), window.secret)
        join = parse_join(link)
        assert (join.address, join.port, join.fingerprint) == ("127.0.0.1", s.hub.control.port, fingerprint(hub_key))
        agent = helper(s, pairing=join)
        s.run(agent)
        assert await until(lambda: s.node() is not None and s.node().connected)
        assert s.hub.control.pairing.paired(s.node().node_id)
    finally:
        await s.close()


async def test_wrong_codes_are_refused_and_use_up_the_window(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key, ban_failures=100)
    await s.start()
    try:
        s.hub.control.pairing.open_window(ttl=60, max_attempts=2)
        for i in range(2):
            agent = helper(s, name=f"guess{i}", pairing=parse_join("AAAAA-AAAAA"))
            with pytest.raises(AgentStopped, match="wrong or expired pairing code"):
                await agent.run()
        assert s.hub.control.pairing.window is None  # two wrong tries: closed
        assert not s.hub.registry.connected
    finally:
        await s.close()


def test_a_relayed_proof_is_bound_to_the_wrong_key():
    pairing = HelperPairing(None, "aa" * 32)
    window = pairing.open_window(ttl=60, max_attempts=5)
    # A machine in the middle showed the helper its own key ("bb..."): the proof can't be replayed here.
    assert pairing.redeem(proof("helper", window.code, "bb" * 32, "node1"), "node1") is None
    assert pairing.redeem(proof("helper", window.code, "aa" * 32, "node2"), "node1") is None
    assert pairing.redeem(proof("helper", window.code, "aa" * 32, "node1"), "node1") == window.code


async def test_a_fake_hub_that_does_not_know_the_code_is_not_trusted(tmp_path):
    cfg = AgentConfig(config_dir=tmp_path)
    agent = AgentClient(cfg, "", "10.0.0.9", 9000, telemetry=FakeTelemetry(), pairing=parse_join("ABCDE-FGH23"))

    class Channel:
        async def recv(self):
            return {"type": "paired", "token": "uh_fake", "proof": "00" * 32}

    with pytest.raises(AgentStopped, match="didn't prove"):
        await agent._finish_pairing(Channel(), "cc" * 32)
    assert load_token(cfg.env_path, environ={}) is None
    assert KnownHubs(cfg.known_hub_path).get(agent.hub_key) is None


async def test_revoking_a_helper_drops_it_and_refuses_it_even_with_the_cluster_token(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key)
    await s.start()
    try:
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        agent = helper(s, pairing=parse_join(window.code))
        task = s.run(agent)
        assert await until(lambda: s.node() is not None and s.node().connected)
        s.hub.control.revoke(s.node())
        with pytest.raises(AgentStopped, match="removed this helper"):
            await task
        same_id = helper(s, token=TOKEN)  # same config dir, so the same node id
        with pytest.raises(AgentStopped, match="removed this helper"):
            await same_id.run()
        # Pairing again lifts it.
        window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
        s.run(helper(s, pairing=parse_join(window.code)))
        assert await until(lambda: s.node().connected)
    finally:
        await s.close()


async def test_the_shared_token_can_be_switched_off(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key, allow_cluster_token=False)
    await s.start()
    try:
        with pytest.raises(AgentStopped, match="only accepts paired helpers"):
            await helper(s, token=TOKEN, pin=fingerprint(hub_key)).run()
    finally:
        await s.close()


@pytest.mark.parametrize(
    "value",
    [
        "ABCD",
        "ABCDE-FGHI1",
        "ultraollama-helper://1.2.3.4:9000/#fp=xx&s=short",
        "ultraollama-helper://h/#s=" + "x" * 40,
    ],
)
def test_bad_codes_and_links(value):
    with pytest.raises(PairingError):
        parse_join(value)


async def test_the_owner_opens_pairing_and_the_helper_remembers_the_hub(tmp_path, hub_key):  # noqa: F811
    from ultraollama.power.admin.service import Admin
    from ultraollama.power.agent.config import load_agent_config

    s = Setup(tmp_path, hub_key)
    await s.start()
    try:
        info = await Admin(s.hub).dispatch("nodes.pair", {"address": "127.0.0.1"})
        assert info["address"] == f"127.0.0.1:{s.hub.control.port}" and len(info["fingerprint"]) == 64
        join = parse_join(info["link"])
        assert join.fingerprint == fingerprint(hub_key)
        agent = helper(s, pairing=parse_join(info["code"]))
        s.run(agent)
        assert await until(lambda: load_token(agent.config.env_path, environ={}) is not None)
        saved = load_agent_config(agent.config.config_dir, env={})
        assert (saved.hub.address, saved.hub.port) == ("127.0.0.1", s.hub.control.port)
        node = s.node()
        assert (await Admin(s.hub).dispatch("nodes.revoke", {"ref": node.node_id}))["name"] == "desk"
        assert await until(lambda: not node.connected)
        assert (await Admin(s.hub).dispatch("nodes.pair_cancel", {})) == {"cancelled": False}
    finally:
        await s.close()
