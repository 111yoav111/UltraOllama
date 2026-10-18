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
(Ollama itself on 11434 for a setup without a hub), as ``ollamagate serve`` does.
"""

from __future__ import annotations

import asyncio
import os
from collections import deque
from pathlib import Path

import typer

from .common.cli import show_notes
from .common.inproc import InProcessTransport
from .config import ENV_PREFIX, Config, ConfigError, default_config_dir, legacy_config_dir, load_config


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


def serve(config_path: Path | None, gate: bool | None, no_tui: bool, allow_root: bool, hub: bool = True) -> None:
    from .gate.__main__ import prepare as prepare_gate
    from .power.__main__ import _run_hub_tui, prepare_hub
    from .power.cli_common import configure_logging, refuse_root

    config, gate_setup = load(config_path)
    run_gate = gate if gate is not None else (config.gate.enabled or gate_setup)
    if not hub and not run_gate:
        typer.secho("Nothing to run: --no-hub without the gate (pass --gate).", fg=typer.colors.RED, err=True)
        raise typer.Exit(2)
    refuse_root(allow_root, "hub")
    log_lines: deque[str] = deque(maxlen=200)
    configure_logging(config.logging.level, None if no_tui else log_lines)

    the_hub = prepare_hub(config, gate_in_front=run_gate) if hub else None
    the_gate = None
    if run_gate:
        transport = InProcessTransport(the_hub.app) if the_hub is not None else None
        bans = the_hub.hub.bans if the_hub is not None else None
        the_gate = prepare_gate(config, no_tui, log_lines, upstream_transport=transport, ban_list=bans)
    if no_tui:
        if the_hub is not None:
            the_hub.print_banner()
        if the_gate is not None:
            the_gate.print_banner()
            where = "in-process to the hub" if the_hub is not None else f"to {config.gate_upstream}"
            typer.echo(f"The gate forwards {where}.")

    async def main() -> None:
        running_hub = await the_hub.start() if the_hub is not None else None
        running_gate = None
        try:
            running_gate = await the_gate.start() if the_gate is not None else None
            servers = [(p.server, r.server_task) for p, r in ((the_hub, running_hub), (the_gate, running_gate)) if r]
            if not no_tui:
                if the_hub is not None:
                    await _run_hub_tui(
                        the_hub.hub, the_hub.server, running_hub.server_task, log_lines, config.logging.level
                    )
                else:
                    from .gate.__main__ import run_tui_or_go_headless
                    from .gate.tui.app import GateTUI

                    tui = GateTUI(
                        the_gate.admin,
                        services=running_gate.server_task,
                        warnings=the_gate.warnings,
                        log_lines=log_lines,
                        ollama_url=config.gate_upstream,
                    )
                    await run_tui_or_go_headless(
                        tui, the_gate.server, running_gate.server_task, log_lines, "ultraollama gate ..."
                    )
            # When one stops (Ctrl+C, the TUI's quit, a crash), stop the other too.
            await asyncio.wait([task for _, task in servers], return_when=asyncio.FIRST_COMPLETED)
            for server, _ in servers:
                server.should_exit = True
            await asyncio.gather(*(task for _, task in servers), return_exceptions=True)
        finally:
            if running_gate is not None:
                await running_gate.stop()
            if running_hub is not None:
                await running_hub.stop()

    asyncio.run(main())
