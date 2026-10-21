"""``ultraollama serve``: this PC's part of the pool, in one process.

* The hub (always, unless ``--no-hub``): the Ollama-compatible front door on
  ``127.0.0.1:11434``, the priority queue, split mode and the helpers' control
  plane.
* The gate (when ``gate.enabled`` or ``--gate``): the authenticated door for
  paired devices. In one process with the hub it forwards in-process, straight
  into the front door's app (``common/inproc.py``): a paired phone gets the
  models the whole pool can run, with its own priority. The front door stays on
  loopback for this machine's clients, with its host and origin checks; from
  outside, the gate's authentication is the only way in.
* One ban list for the gate and the control plane.

``--no-hub`` runs the gate alone, forwarding over loopback to ``gate.upstream``
(Ollama itself on 11434 for a setup without a hub), as ``ultraollama gate serve`` does.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections import deque
from pathlib import Path
from typing import Any

import typer

from .common.cli import show_notes
from .common.inproc import InProcessTransport
from .common.ipc import run_dir
from .config import ENV_PREFIX, Config, ConfigError, default_config_dir, legacy_config_dir, load_config
from .gui import HOST as GUI_HOST
from .gui import LINK_FILE, OPEN_FILE, open_page


def load(config_path: Path | None) -> tuple[Config, bool]:
    """The config, and whether it came from OllamaGate's old dir (a gate setup)."""
    new, old_gate, old_power = default_config_dir(), legacy_config_dir("gate"), legacy_config_dir("power")
    unresolved = not (os.environ.get(ENV_PREFIX + "CONFIG_DIR") or new.exists() or config_path)
    if unresolved and old_gate.is_dir() and old_power.is_dir():
        typer.secho(
            f"Both {old_gate} and {old_power} exist: run `ultraollama config migrate` first, "
            "so the gate and the hub share one config dir.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(2)
    program = "gate" if unresolved and old_gate.is_dir() else "power"
    try:
        config = load_config(config_path, program=program)
    except ConfigError as exc:
        typer.secho(f"Config error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    show_notes(config)
    return config, program == "gate"


def first_run(config: Config) -> bool:
    """Nothing set up yet: make the config dir, token and key (`ultraollama power init`) instead of failing."""
    if (config.config_dir / "config.toml").exists() or config.env_path.exists():
        return False
    from .power.__main__ import init

    typer.secho("First run: setting this PC up as the hub.", bold=True)
    init(config_path=None, rotate_token=False)
    typer.echo()
    return True


def link_lockdown(state: Any, hub: Any) -> None:
    """The gate's lockdown also pauses lending: remote devices and helpers stop together."""
    pending: set[asyncio.Future[Any]] = set()

    def changed(on: bool) -> None:
        task = asyncio.ensure_future(hub.set_lockdown(on))
        pending.add(task)
        task.add_done_callback(pending.discard)

    state.on_lockdown_change = changed


def serve(
    config_path: Path | None,
    gate: bool | None,
    no_tui: bool,
    allow_root: bool,
    hub: bool = True,
    tui: bool = False,
    browser: bool = True,
) -> None:
    """``tui``: the terminal admin screens. Otherwise plain logs here, and the admin GUI in the browser."""
    from .gate.__main__ import prepare as prepare_gate
    from .power.__main__ import _run_hub_tui, prepare_hub
    from .power.cli_common import configure_logging, refuse_root

    tui = tui and not no_tui
    config, gate_setup = load(config_path)
    if hub and config_path is None and first_run(config):
        config, gate_setup = load(config_path)
    run_gate = gate if gate is not None else (config.gate.enabled or gate_setup)
    if not hub and not run_gate:
        typer.secho("Nothing to run: --no-hub without the gate (pass --gate).", fg=typer.colors.RED, err=True)
        raise typer.Exit(2)
    refuse_root(allow_root, "hub")
    log_lines: deque[str] = deque(maxlen=200)
    with_gui = config.gui.enabled and not tui
    configure_logging(config.logging.level, log_lines if tui or with_gui else None, echo=not tui)

    the_hub = prepare_hub(config, gate_in_front=run_gate) if hub else None
    the_gate = None
    if run_gate:
        transport = InProcessTransport(the_hub.app) if the_hub is not None else None
        bans = the_hub.hub.bans if the_hub is not None else None
        the_gate = prepare_gate(config, not tui, log_lines, upstream_transport=transport, ban_list=bans)
        if the_hub is not None:
            from .identities import Identities

            link_lockdown(the_gate.state, the_hub.hub)
            the_gate.admin.identities = Identities(the_gate.admin, the_hub.hub)
    the_gui = gui_server = gui_sock = None
    if with_gui:
        the_gui, gui_server, gui_sock = prepare_gui(config, the_hub, the_gate, log_lines)
    if not tui:
        if the_hub is not None:
            the_hub.print_banner()
        if the_gate is not None:
            the_gate.print_banner()
            where = "in-process to the hub" if the_hub is not None else f"to {config.gate_upstream}"
            typer.echo(f"The gate forwards {where}.")

    async def main() -> list[Exception]:
        running_hub = await the_hub.start() if the_hub is not None else None
        running_gate = None
        link_files: Path | None = None
        try:
            running_gate = await the_gate.start() if the_gate is not None else None
            servers = [(p.server, r.server_task) for p, r in ((the_hub, running_hub), (the_gate, running_gate)) if r]
            if the_gui is not None:
                servers.append((gui_server, asyncio.ensure_future(gui_server.serve(sockets=[gui_sock]))))
                link_files = run_dir(config.config_dir)
                page = the_gui.write_link(link_files)
                opened = browser and config.gui.open_browser and open_page(page)
                typer.echo(
                    f"Admin GUI on http://{GUI_HOST}:{config.gui.port}: "
                    + ("opened in your browser; `uo gui` opens it again." if opened else "`uo gui` opens it.")
                )
            if tui:
                from .gate.__main__ import run_tui_or_go_headless

                if the_hub is not None and the_gate is not None:
                    from .pool_tui import PoolTUI
                    from .power.admin.service import Admin as HubAdmin

                    pool = PoolTUI(
                        the_gate.admin,
                        HubAdmin(the_hub.hub),
                        services=running_hub.server_task,
                        warnings=the_gate.warnings,
                        log_lines=log_lines,
                        ollama_url=config.gate_upstream,
                    )
                    await run_tui_or_go_headless(
                        pool, the_hub.server, running_hub.server_task, log_lines, "ultraollama gate|power ..."
                    )
                elif the_hub is not None:
                    await _run_hub_tui(
                        the_hub.hub, the_hub.server, running_hub.server_task, log_lines, config.logging.level
                    )
                else:
                    from .gate.tui.app import GateTUI

                    gate_tui = GateTUI(
                        the_gate.admin,
                        services=running_gate.server_task,
                        warnings=the_gate.warnings,
                        log_lines=log_lines,
                        ollama_url=config.gate_upstream,
                    )
                    await run_tui_or_go_headless(
                        gate_tui, the_gate.server, running_gate.server_task, log_lines, "ultraollama gate ..."
                    )
            # When one stops (Ctrl+C, the TUI's quit, a crash), stop the others too.
            await asyncio.wait([task for _, task in servers], return_when=asyncio.FIRST_COMPLETED)
            for server, _ in servers:
                server.should_exit = True
            results = await asyncio.gather(*(task for _, task in servers), return_exceptions=True)
        finally:
            if link_files is not None:
                remove_link(link_files)
            if running_gate is not None:
                await running_gate.stop()
            if running_hub is not None:
                await running_hub.stop()
        return [r for r in results if isinstance(r, Exception)]

    # A server that dies must say so: in a TUI or a launcher's window, a quiet exit 0 looks like nothing ran.
    errors = asyncio.run(main())
    for exc in errors:
        typer.secho(f"A server stopped with an error: {type(exc).__name__}: {exc}", fg=typer.colors.RED, err=True)
    if errors:
        raise typer.Exit(1)


def prepare_gui(config: Config, the_hub: Any, the_gate: Any, log_lines: deque[str]) -> tuple[Any, Any, Any]:
    """The admin GUI over whichever parts run here; exits with a clear message on a busy port."""
    from .common.netsock import address_in_use
    from .gui import Gui, build_server

    hub_admin = None
    if the_hub is not None:
        from .power.admin.service import Admin as HubAdmin

        hub_admin = HubAdmin(the_hub.hub)
    the_gui = Gui(
        config.gui.port,
        gate_admin=the_gate.admin if the_gate is not None else None,
        hub_admin=hub_admin,
        log_lines=log_lines,
        ollama_url=None if the_hub is not None else config.gate_upstream,
        gate_warnings=the_gate.warnings if the_gate is not None else [],
    )
    try:
        server, sock = build_server(the_gui)
    except OSError as exc:
        why = "the port is in use (another `uo serve`?)" if address_in_use(exc) else str(exc)
        typer.secho(
            f"Cannot start the admin GUI on {GUI_HOST}:{config.gui.port}: {why}. "
            "Set gui.port, or gui.enabled = false, in config.toml.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(1) from None
    return the_gui, server, sock


def remove_link(directory: Path) -> None:
    for name in (LINK_FILE, OPEN_FILE):
        with contextlib.suppress(OSError):
            (directory / name).unlink()
