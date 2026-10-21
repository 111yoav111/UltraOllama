"""Command-line entry point for ``ultraollama``.

The two programs keep their own command trees under ``gate`` and ``power``,
exactly as they were, so ``ultraollama gate devices list`` is the old
``ultraollama gate devices list``. The ``ollamagate`` and ``ollamapower`` scripts
still exist as aliases for old muscle memory and service files.
"""

from __future__ import annotations

from pathlib import Path

import typer

from . import __version__, easy
from .gate.__main__ import cli as gate_cli
from .power.__main__ import cli as power_cli
from .power.agent.cli import agent_cli
from .power.cli_common import tolerant_stdio

EVERYDAY = "Everyday"
EVERYTHING = "Every command (the long forms)"
cli = typer.Typer(
    add_completion=False,
    help="UltraOllama - pool your PCs for Ollama and use them securely from anywhere. `uo` is short for it.",
    epilog=(
        "Getting started: on the PC with Ollama, `uo setup` then `uo serve`. "
        "To add a helper PC: `uo pair --helper` on the hub, then `uo join <code> --hub <address>` on the helper. "
        "To use your models from a phone: `uo pair`."
    ),
)
cli.add_typer(
    gate_cli,
    name="gate",
    rich_help_panel=EVERYTHING,
    help="The secure remote door: pairing, devices, limits (was `ollamagate`)",
)
cli.add_typer(
    power_cli,
    name="power",
    rich_help_panel=EVERYTHING,
    help="The hub and its helpers: split big models across PCs (was `ollamapower`)",
)
cli.add_typer(
    agent_cli, name="agent", rich_help_panel=EVERYTHING, help="Run this PC as a helper that lends its GPU/CPU to a hub"
)


config_cli = typer.Typer(no_args_is_help=True, help="The one config.toml both programs read")
cli.add_typer(config_cli, name="config", rich_help_panel=EVERYTHING)


@config_cli.command("migrate")
def config_migrate(
    gate_dir: Path | None = typer.Option(None, "--gate-dir", help="OllamaGate's config dir (default: its usual one)"),
    power_dir: Path | None = typer.Option(
        None, "--power-dir", help="OllamaPower's config dir (default: its usual one)"
    ),
    target: Path | None = typer.Option(
        None, "--to", help="The new config dir (default: ULTRAOLLAMA_CONFIG_DIR or the usual one)"
    ),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would happen, change nothing"),
) -> None:
    """Merge OllamaGate's and OllamaPower's config dirs into one (copies; the old dirs stay)."""
    import os

    from . import migrate
    from .config import ENV_PREFIX, ConfigError, default_config_dir, legacy_config_dir

    gate_dir = gate_dir or legacy_config_dir("gate")
    power_dir = power_dir or legacy_config_dir("power")
    target = target or Path(os.environ.get(ENV_PREFIX + "CONFIG_DIR") or default_config_dir())
    found = [d for d in (gate_dir, power_dir) if d.is_dir()]
    if not found:
        typer.secho(f"Nothing to migrate: neither {gate_dir} nor {power_dir} exists.", fg=typer.colors.YELLOW)
        raise typer.Exit(0)
    try:
        plan = migrate.plan(gate_dir if gate_dir.is_dir() else None, power_dir if power_dir.is_dir() else None, target)
    except ConfigError as exc:
        typer.secho(f"Can't migrate: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None
    typer.echo(f"From: {', '.join(str(d) for d in found)}")
    typer.echo(f"To:   {target}")
    for note in plan.notes:
        typer.echo(f"  config: {note}")
    for src, dst in plan.copies:
        typer.echo(f"  copy:   {src} -> {dst}")
    typer.echo(f"  write:  {target / 'config.toml'}")
    if dry_run:
        typer.echo("Dry run: nothing was changed.")
        return
    migrate.apply(plan)
    typer.secho("Done. Both programs now use the new dir.", fg=typer.colors.GREEN)
    typer.echo("The old dirs were left as they were; delete them once everything works.")


devices_cli = typer.Typer(
    no_args_is_help=True,
    help="Everything paired, in one list: clients (use models) and helpers (lend compute)",
)
cli.add_typer(devices_cli, name="devices", rich_help_panel=EVERYDAY)
RoleOption = typer.Option(None, "--role", help="Only clients or only helpers", case_sensitive=False)


def _print_identity(d: dict) -> None:
    from .common.textsafe import safe
    from .gate.__main__ import _ts

    roles = "+".join(d["roles"])
    typer.echo(
        f"{d['id'][:8]:10} {safe(d['name'])[:24]:24} {roles:14} {d['status']:12} "
        f"{safe(d['last_ip'] or '-'):40} {_ts(d['last_seen'])}"
    )


@devices_cli.command("list")
def devices_list(
    role: str | None = RoleOption,
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
) -> None:
    """List every paired device with its roles: client, helper, or both."""
    from .gate.__main__ import _call

    rows = _call(config_path, "identities.list", role=role.lower() if role else None)
    if not rows and role:
        typer.echo(f"No {role.lower()}s paired.")
        return
    if not rows:
        typer.echo("Nothing paired. Pair a device with `ultraollama gate pair`, a helper with `power nodes pair`.")
        return
    typer.echo(f"{'ID':10} {'NAME':24} {'ROLES':14} {'STATUS':12} {'LAST IP':40} LAST SEEN")
    for d in rows:
        _print_identity(d)


@devices_cli.command("revoke")
def devices_revoke(
    ref: str = typer.Argument(..., help="Id, id prefix or name"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Don't ask for confirmation"),
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
) -> None:
    """Revoke a device in every role: a client's streams are cut, a helper is dropped. Both must pair again."""
    from .common.textsafe import safe
    from .gate.__main__ import _call

    if not yes:
        typer.confirm(f"Revoke {ref} (every role)?", abort=True)
    d = _call(config_path, "identities.revoke", ref=ref)
    typer.echo(f"Revoked {safe(d['name'])!r} ({'+'.join(d['roles'])}).")
    if d.get("note"):
        typer.secho(f"Note: {d['note']}.", fg=typer.colors.YELLOW)


@devices_cli.command("link")
def devices_link(
    client: str = typer.Argument(..., help="The paired client device (id, prefix or name)"),
    helper: str = typer.Argument(..., help="The helper on the same PC (id, prefix or name)"),
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
) -> None:
    """Show a client and a helper on the same PC as one device (one row, one revoke). Until restart."""
    from .gate.__main__ import _call

    _print_identity(_call(config_path, "identities.link", client=client, helper=helper))


@devices_cli.command("unlink")
def devices_unlink(
    ref: str = typer.Argument(..., help="Id, id prefix or name"),
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
) -> None:
    """Split a linked device back into its client and its helper."""
    from .gate.__main__ import _call

    _print_identity(_call(config_path, "identities.unlink", ref=ref))


@devices_cli.command("audit")
def devices_audit(
    role: str | None = RoleOption,
    limit: int = typer.Option(50, "--limit", "-n", min=1, max=5000),
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
) -> None:
    """The one audit log (metadata only): pairing, revokes, helpers joining and leaving, failed logins."""
    from .common.textsafe import safe
    from .gate.__main__ import _call, _ts

    for e in _call(config_path, "identities.audit", role=role.lower() if role else None, limit=limit):
        who = (e["device_id"] or "")[:8]
        extra = " ".join(f"{k}={safe(str(v))}" for k, v in e["detail"].items() if k != "role")
        typer.echo(f"{_ts(e['ts'])}  {e['event']:22} {e['role'] or '-':7} {who:9} {safe(e['ip'] or '-'):18} {extra}")


@cli.callback(invoke_without_command=True)
def _root(ctx: typer.Context) -> None:
    """`uo` alone: where this PC is in the setup and what to do next (`uo --help` lists every command)."""
    if ctx.invoked_subcommand is None:
        for line in easy.next_steps():
            typer.echo(line)


easy.register(cli, EVERYDAY, ("setup",))


@cli.command(rich_help_panel=EVERYDAY)
def serve(
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
    gate: bool | None = typer.Option(None, "--gate/--no-gate", help="Run the gate too (default: gate.enabled)"),
    hub: bool = typer.Option(
        True, "--hub/--no-hub", help="Run the hub (off: the gate alone, forwarding over loopback)"
    ),
    tui: bool = typer.Option(False, "--tui", help="The admin screens in this terminal instead of the browser"),
    browser: bool = typer.Option(True, "--browser/--no-browser", help="Open the admin GUI in the browser"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Plain logs only (the default; kept for scripts)", hidden=True),
    allow_root: bool = typer.Option(False, "--allow-root", help="Run even as root/Administrator (not recommended)"),
) -> None:
    """Run this PC's part: the hub, and the gate in front of it when enabled (one process)."""
    from .serve import serve as run

    run(config_path, gate, no_tui, allow_root, hub, tui=tui, browser=browser)


@cli.command(rich_help_panel=EVERYDAY)
def gui(
    config_path: Path | None = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False),
    print_link: bool = typer.Option(False, "--print", help="Print the link instead (e.g. for `ssh -L`)"),
) -> None:
    """Open the admin GUI of the running `uo serve` in your browser."""
    from .common.cli import load_or_exit
    from .common.ipc import run_dir
    from .config import load_config
    from .gui import LINK_FILE, OPEN_FILE, open_page, read_link

    config = load_or_exit(load_config, config_path)
    directory = run_dir(config.config_dir)
    link = read_link(directory / LINK_FILE)
    if link is None:
        typer.secho("The admin GUI isn't running. Start it with `uo serve`.", fg=typer.colors.RED, err=True)
        raise typer.Exit(3)
    if print_link or not open_page(directory / OPEN_FILE):
        typer.echo(link)


easy.register(cli, EVERYDAY, ("pair", "join", "status", "doctor"))


@cli.command(rich_help_panel=EVERYTHING)
def version() -> None:
    """Print the UltraOllama version."""
    typer.echo(f"ultraollama {__version__}")


def main() -> None:
    tolerant_stdio()
    cli()


if __name__ == "__main__":
    main()
