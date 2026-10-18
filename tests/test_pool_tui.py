"""The one admin TUI: the hub's tabs and the gate's in one window, driven with Textual's pilot."""

from __future__ import annotations

from textual.widgets import DataTable, TabbedContent

from ultraollama.common.tui import ConfirmScreen
from ultraollama.gate.admin.service import Admin as GateAdmin
from ultraollama.gate.state import State
from ultraollama.pool_tui import PoolTUI
from ultraollama.power.admin.service import Admin as HubAdmin
from ultraollama.serve import link_lockdown

from .gate.test_tui import add_device, plain, until
from .power.test_control import Setup, hub_key  # noqa: F401 - fixture
from .power.test_control import until as until_async


async def make_app(tmp_path, hub_key):  # noqa: F811
    s = Setup(tmp_path, hub_key)
    await s.start()
    agent = s.agent(name="gamer-pc", max_vram_gb=10.0)
    s.run(agent)
    assert await until_async(lambda: s.node("gamer-pc") is not None and s.node("gamer-pc").telemetry)
    state = State(bans=s.hub.bans)
    link_lockdown(state, s.hub)
    gate_admin = GateAdmin(state, s.hub.config, "ab" * 32)
    add_device(state, "phone")
    return s, state, PoolTUI(gate_admin, HubAdmin(s.hub))


async def test_every_tab_is_one_key_away(tmp_path, hub_key):  # noqa: F811
    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 50)) as pilot:
            tabs = app.query_one(TabbedContent)
            assert tabs.active == "overview" and "1 lending" in plain(app, "#hub-status")
            for key, tab in zip(
                "1234567890",
                ("overview", "nodes", "models", "log", "dashboard", "devices", "pairing", "audit", "bans", "settings"),
                strict=True,
            ):
                await pilot.press(key)
                assert await until(pilot, lambda tab=tab: tabs.active == tab), tab
            await pilot.press("2")
            nodes = app.query_one("#node-table", DataTable)
            assert await until(pilot, lambda: nodes.row_count == 1)
            await pilot.press("6")
            devices = app.query_one("#device-table", DataTable)
            assert await until(pilot, lambda: devices.row_count == 1)
    finally:
        await s.close()


async def test_shared_keys_follow_the_tab(tmp_path, hub_key):  # noqa: F811
    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 50)) as pilot:
            tabs = app.query_one(TabbedContent)
            # On the Helpers tab, p pauses the selected helper ...
            await pilot.press("2")
            nodes = app.query_one("#node-table", DataTable)
            assert await until(pilot, lambda: nodes.row_count == 1)
            await pilot.press("p")
            assert await until(pilot, lambda: s.node("gamer-pc").hub_paused)
            # ... and on a gate tab it opens pairing.
            await pilot.press("5")
            await pilot.press("p")
            assert await until(pilot, lambda: tabs.active == "pairing")
            # / filters helpers on the hub's tabs and searches devices on the gate's.
            await pilot.press("4", "/")
            assert await until(pilot, lambda: app.focused is not None and app.focused.id == "log-filter")
            await pilot.press("escape", "6", "/")
            assert await until(pilot, lambda: app.focused is not None and app.focused.id == "device-search")
    finally:
        await s.close()


async def test_one_key_lockdown_stops_devices_and_lending(tmp_path, hub_key):  # noqa: F811
    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 50)) as pilot:
            await pilot.press("ctrl+l")
            assert await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            assert "pause lending" in app.screen.question
            await pilot.press("y")
            assert await until(pilot, lambda: state.lockdown and s.node("gamer-pc").status == "paused")
            await pilot.press("ctrl+l", "y")
            assert await until(pilot, lambda: not state.lockdown and s.node("gamer-pc").status == "lending")
    finally:
        await s.close()


async def test_quit_asks_first(tmp_path, hub_key):  # noqa: F811
    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 50)) as pilot:
            await pilot.press("q")
            assert await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            await pilot.press("n")
            assert await until(pilot, lambda: not isinstance(app.screen, ConfirmScreen))
            assert not app.quit_confirmed
            await pilot.press("q", "y")
            assert await until(pilot, lambda: app.quit_confirmed)
    finally:
        await s.close()


async def test_no_widget_id_is_used_twice(tmp_path, hub_key):  # noqa: F811
    # Both programs' widgets live in one DOM now: a shared id would make one side draw into the other.
    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 50)) as pilot:
            await pilot.pause()
            ids = [w.id for w in app.screen.walk_children() if w.id]
            assert len(ids) == len(set(ids)), sorted({i for i in ids if ids.count(i) > 1})
    finally:
        await s.close()


async def test_add_and_revoke_a_helper_from_the_helpers_tab(tmp_path, hub_key):  # noqa: F811
    from ultraollama.common.tui import MessageScreen

    s, state, app = await make_app(tmp_path, hub_key)
    try:
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.press("2")
            nodes = app.query_one("#node-table", DataTable)
            assert await until(pilot, lambda: nodes.row_count == 1)
            await pilot.press("a")
            assert await until(pilot, lambda: isinstance(app.screen, MessageScreen))
            assert s.hub.control.pairing.window is not None
            await pilot.press("escape", "r")
            assert await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            await pilot.press("y")
            assert await until(pilot, lambda: s.hub.control.pairing.revoked(s.node("gamer-pc").node_id))
    finally:
        await s.close()


async def test_revoking_a_linked_device_ends_both_roles(tmp_path, hub_key):  # noqa: F811
    from ultraollama.identities import Identities

    s, state, app = await make_app(tmp_path, hub_key)
    try:
        app.gate_admin.identities = Identities(app.gate_admin, s.hub)
        app.gate_admin.identities_link("phone", "gamer-pc")
        node_id = s.node("gamer-pc").node_id
        async with app.run_test(size=(180, 60)) as pilot:
            await pilot.press("6")
            devices = app.query_one("#device-table", DataTable)
            assert await until(pilot, lambda: devices.row_count == 1)
            assert "(+ helper)" in str(devices.get_row_at(0)[1])
            await pilot.press("r")
            assert await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))
            assert "as a client and as a helper" in app.screen.question
            await pilot.press("y")
            assert await until(pilot, lambda: s.hub.control.pairing.revoked(node_id))
            assert state.list_devices()[0].status.value == "revoked"
            await pilot.press("8")
            audit = app.query_one("#audit-table", DataTable)
            assert await until(
                pilot, lambda: any("helper_revoked" in str(r[1]) for r in map(audit.get_row_at, range(audit.row_count)))
            )
    finally:
        await s.close()
