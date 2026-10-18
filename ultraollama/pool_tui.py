"""The one admin TUI of ``ultraollama serve``: the hub's tabs and the gate's, in one window.

It is the hub TUI and the gate TUI combined (``PoolTUI(GateTUI, HubTUI)``):
each keeps its own panes, tables, actions and refresh, and this class only
decides who handles what. Keys that both programs use are scoped by tab with
``check_action``: on the Helpers tab ``p`` pauses a helper, elsewhere it opens
pairing; ``/`` filters on the hub's tabs and searches on the gate's.

Ctrl+L is the one-key lockdown: it rejects every remote device, cuts their
streams, closes pairing and pauses lending from every helper (see
``serve.link_lockdown``). ``q`` quits both.
"""

from __future__ import annotations

import asyncio
from collections import deque
from typing import Any

from textual.binding import Binding
from textual.widgets import Input, TabbedContent

from .common.tui import ConfirmScreen
from .gate.tui.app import GateTUI
from .power.hub.tui.app import MODEL_ACTIONS, NODE_ACTIONS, HubTUI

# Tab order and number keys: the hub's tabs first, then the gate's.
TABS = ("overview", "nodes", "models", "log", "dashboard", "devices", "pairing", "audit", "bans", "settings")
TITLES = {
    "overview": "Overview",
    "nodes": "Helpers",
    "detail": "Helper detail",
    "models": "Models",
    "log": "Log",
    "dashboard": "Remote",
    "devices": "Devices",
    "pairing": "Pairing",
    "audit": "Audit",
    "bans": "Bans",
    "settings": "Settings",
}


def _numbered(tab: str) -> str:
    return f"{(TABS.index(tab) + 1) % 10} {TITLES[tab]}" if tab in TABS else TITLES[tab]


class PoolTUI(GateTUI, HubTUI, inherit_bindings=False):
    TITLE = "UltraOllama"
    CSS_PATH = ["gate/tui/gate.tcss", "power/tui/power.tcss"]
    ENABLE_COMMAND_PALETTE = False
    GATE_TAB_TITLES = {tab: _numbered(tab) for tab in GateTUI.GATE_TABS}
    HUB_TAB_TITLES = {tab: _numbered(tab) for tab in HubTUI.HUB_TABS}
    LOCKDOWN_QUESTION = (
        "LOCKDOWN: reject every remote device, cut their streams, close pairing\n"
        "and pause lending from every helper? Devices and helpers are kept."
    )
    BINDINGS = [
        # The hub's helper and model keys first: on their tabs they win over the gate's (see check_action).
        Binding("p", "node_pause", "Pause/resume"),
        Binding("k", "node_kick", "Kick"),
        Binding("n", "node_net_test", "Net test"),
        Binding("t", "node_tunnel", "Tunnel"),
        Binding("m", "node_tunnel_test", "Tunnel test"),
        Binding("x", "node_forget", "Forget"),
        Binding("a", "node_pair", "Add helper"),
        Binding("r", "node_revoke", "Revoke"),
        Binding("b", "model_benchmark", "Benchmark"),
        Binding("l", "model_pin_split", "Pin split"),
        Binding("f", "model_force_local", "Force local"),
        Binding("u", "model_unpin", "Automatic"),
        Binding("/", "filter", "Filter"),
        Binding("/", "search", "Search"),
        Binding("p", "pair", "Pair"),
        Binding("ctrl+l", "lockdown", "LOCKDOWN", priority=True),
        Binding("q", "quit_pool", "Quit"),
        Binding("ctrl+q", "quit_pool", "Quit", show=False, priority=True),
        *(Binding(str((i + 1) % 10), f"tab('{tab}')", TITLES[tab], show=False) for i, tab in enumerate(TABS)),
    ]

    def __init__(
        self,
        gate_admin: Any,
        hub_admin: Any,
        *,
        services: asyncio.Future[Any] | None = None,
        warnings: list[str] | None = None,
        log_lines: deque[str] | None = None,
        ollama_url: str | None = None,
    ) -> None:
        super(HubTUI, self).__init__()  # App's own __init__: each part's state is set up below
        self.services = services
        self.log_lines = log_lines if log_lines is not None else deque(maxlen=200)
        self.quit_confirmed = False
        self._init_gate(gate_admin, warnings, ollama_url)
        self._init_hub(hub_admin)

    def compose(self) -> Any:
        from textual.widgets import Footer, Header

        yield Header(show_clock=True)
        with TabbedContent(initial="overview"):
            yield from self.compose_hub_panes()
            yield from self.compose_gate_panes()
        yield Footer()

    def on_mount(self) -> None:
        self._mount_hub()
        self._mount_gate()
        if self.services is not None:
            self.run_worker(self._run_services(), exclusive=True, group="services")
        self.refresh_visible()
        self.refresh_all()

    # ----- who handles what --------------------------------------------------------------

    def _active(self) -> str:
        try:
            return self.query_one(TabbedContent).active
        except Exception:  # noqa: BLE001 - not mounted yet
            return ""

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        tab = self._active()
        if action in NODE_ACTIONS or action in MODEL_ACTIONS:
            return HubTUI.check_action(self, action, parameters)
        if action == "filter":
            return tab in HubTUI.HUB_TABS
        if action == "search":
            return tab not in HubTUI.HUB_TABS
        return True

    def action_tab(self, tab: str) -> None:
        if tab in GateTUI.GATE_TABS:
            GateTUI.action_tab(self, tab)
        else:
            HubTUI.action_tab(self, tab)

    def _focus_tab(self, tab: str) -> None:
        if tab in GateTUI.GATE_TABS:
            GateTUI._focus_tab(self, tab)
        else:
            HubTUI._focus_tab(self, tab)

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self.refresh_bindings()
        if (event.pane.id or "") in GateTUI.GATE_TABS:
            GateTUI.on_tabbed_content_tab_activated(self, event)
        else:
            HubTUI.on_tabbed_content_tab_activated(self, event)

    def on_input_changed(self, event: Input.Changed) -> None:
        GateTUI.on_input_changed(self, event)
        HubTUI.on_input_changed(self, event)

    def on_key(self, event: Any) -> None:
        focused = self.focused.id if isinstance(self.focused, Input) else None
        if focused in ("device-search", "audit-filter"):
            GateTUI.on_key(self, event)
        elif focused in ("node-filter", "log-filter"):
            HubTUI.on_key(self, event)

    def action_quit_pool(self) -> None:
        if isinstance(self.screen, ConfirmScreen):
            return

        def done(ok: bool | None) -> None:
            if ok:
                self._exit_requested = True
                self.quit_confirmed = True
                self.exit()

        self.push_screen(
            ConfirmScreen("Quit? This stops the hub, its helpers' work and the gate; every device must pair again."),
            done,
        )
