"""One identity model: clients and helpers in one list, with one revoke and one audit log."""

from __future__ import annotations

import pytest

from ultraollama.config import Config
from ultraollama.gate.admin.ipc import AdminError
from ultraollama.gate.admin.service import Admin
from ultraollama.gate.server import auth
from ultraollama.gate.state import State
from ultraollama.identities import Identities
from ultraollama.power.agent.client import AgentStopped
from ultraollama.power.hub.helper_pairing import parse_join

from .power.test_control import Setup, hub_key, until  # noqa: F401 - fixture
from .power.test_helper_pairing import helper


def add_client(admin: Admin, name: str = "phone"):
    token = auth.new_device_token()
    return admin.state.add_device(
        name=name, token_hash=auth.hash_token(token), token_prefix=auth.display_prefix(token), paired_via="code"
    )


def gate_admin() -> Admin:
    return Admin(State(), Config(), None)


async def started(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key)
    await s.start()
    admin = gate_admin()
    admin.identities = Identities(admin, s.hub)
    return s, admin


async def pair_helper(s: Setup, name: str = "desk"):
    window = s.hub.control.pairing.open_window(ttl=60, max_attempts=3)
    task = s.run(helper(s, name=name, pairing=parse_join(window.code)))
    assert await until(lambda: s.node(name) is not None and s.node(name).connected)
    return task


def by_name(rows):
    return {r["name"]: r for r in rows}


async def test_one_list_with_roles(tmp_path, hub_key):  # noqa: F811
    s, admin = await started(tmp_path, hub_key)
    try:
        phone = add_client(admin)
        await pair_helper(s)
        s.run(s.agent("rig"))  # an old helper on the cluster token is listed too
        assert await until(lambda: s.node("rig") is not None and s.node("rig").connected)
        rows = by_name(await admin.dispatch("identities.list", {}))
        assert rows["phone"]["roles"] == ["client"] and rows["phone"]["id"] == phone.id
        assert rows["desk"]["roles"] == ["helper"] and rows["desk"]["helper"]["credential"] == "own token"
        assert rows["rig"]["helper"]["credential"] == "cluster token"
        assert rows["desk"]["status"] == "lending"
        helpers = await admin.dispatch("identities.list", {"role": "helper"})
        assert sorted(r["name"] for r in helpers) == ["desk", "rig"]
        with pytest.raises(AdminError, match="role is client or helper"):
            await admin.dispatch("identities.list", {"role": "admin"})
    finally:
        await s.close()


async def test_a_linked_pc_is_one_device_and_one_revoke_ends_both_roles(tmp_path, hub_key):  # noqa: F811
    s, admin = await started(tmp_path, hub_key)
    try:
        laptop = add_client(admin, "laptop")
        task = await pair_helper(s, "laptop-gpu")
        row = await admin.dispatch("identities.link", {"client": "laptop", "helper": "laptop-gpu"})
        assert row["roles"] == ["client", "helper"] and row["id"] == laptop.id
        assert [r["name"] for r in await admin.dispatch("identities.list", {})] == ["laptop"]  # one row
        # Found by the helper's id too.
        assert (await admin.dispatch("identities.list", {}))[0]["helper"]["id"] == s.node("laptop-gpu").node_id
        node_id = s.node("laptop-gpu").node_id
        assert admin._identities().find(node_id[:6])["id"] == laptop.id

        revoked = await admin.dispatch("identities.revoke", {"ref": "laptop"})
        assert revoked["status"] == "revoked" and revoked["roles"] == ["client"]  # the link goes with it
        assert laptop.status.value == "revoked"
        with pytest.raises(AgentStopped, match="removed this helper"):
            await task
        assert s.hub.control.pairing.revoked(node_id)
        events = [(e["event"], e["role"]) for e in await admin.dispatch("identities.audit", {})]
        assert ("admin_link", "client") in events
        assert ("admin_revoke", "client") in events and ("helper_revoked", "helper") in events
    finally:
        await s.close()


async def test_helper_events_go_into_the_one_audit_log_as_metadata(tmp_path, hub_key):  # noqa: F811
    s, admin = await started(tmp_path, hub_key)
    try:
        add_client(admin)
        task = await pair_helper(s)
        task.cancel()
        assert await until(lambda: not s.node().connected)
        audit = await admin.dispatch("identities.audit", {"role": "helper"})
        events = [e["event"] for e in audit]
        assert "helper_paired" in events and "helper_connected" in events and "helper_disconnected" in events
        connected = next(e for e in audit if e["event"] == "helper_connected")
        assert connected["device_id"] == s.node().node_id and connected["ip"] == "127.0.0.1"
        assert connected["detail"]["name"] == "desk"
        # Only metadata is ever copied, whatever a hub event carries.
        admin.identities.on_hub_event("node_join", {"node": "n1", "name": "x", "token": "secret", "prompt": "hi"})
        assert set(admin.state.audit_log[-1].detail) == {"name", "role"}
        assert all(e["role"] == "helper" for e in audit)
    finally:
        await s.close()


def test_failed_helper_logins_are_capped_like_the_gates():
    admin = gate_admin()
    ids = Identities(admin)
    for _ in range(50):
        ids.on_hub_event("auth_failed", {"ip": "203.0.113.9", "reason": "wrong cluster token"})
    failed = [e for e in admin.state.audit_log if e.event == "helper_auth_failed"]
    assert 0 < len(failed) < 50 and failed[0].detail == {"reason": "wrong cluster token", "role": "helper"}


async def test_the_gate_alone_lists_its_clients():
    admin = gate_admin()
    add_client(admin, "phone")
    rows = await admin.dispatch("identities.list", {})
    assert [(r["name"], r["roles"]) for r in rows] == [("phone", ["client"])]
    assert (await admin.dispatch("identities.revoke", {"ref": "PHONE"}))["status"] == "revoked"
    entries = await admin.dispatch("identities.audit", {"role": "client"})
    assert [e["event"] for e in entries] == ["admin_revoke"]


async def test_bad_references(tmp_path, hub_key):  # noqa: F811
    s, admin = await started(tmp_path, hub_key)
    try:
        add_client(admin, "twin")
        add_client(admin, "twin")
        await pair_helper(s)
        for cmd, args, error in [
            ("identities.revoke", {"ref": "nobody"}, "no device"),
            ("identities.revoke", {"ref": "twin"}, "matches 2 devices"),
            ("identities.link", {"client": "desk", "helper": "desk"}, "isn't a paired client"),
            ("identities.unlink", {"ref": "desk"}, "isn't linked"),
            ("identities.audit", {"limit": 0}, "limit"),
        ]:
            with pytest.raises(AdminError, match=error):
                await admin.dispatch(cmd, args)
    finally:
        await s.close()


def test_the_cli_has_one_devices_command():
    from typer.testing import CliRunner

    from ultraollama.__main__ import cli

    out = CliRunner().invoke(cli, ["devices", "--help"]).output
    for command in ("list", "revoke", "link", "unlink", "audit"):
        assert command in out
