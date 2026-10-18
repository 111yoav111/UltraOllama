"""Command-line entry point for ``ultraollama``.

The two programs keep their own command trees under ``gate`` and ``power``,
exactly as they were, so ``ultraollama gate devices list`` is the old
``ollamagate devices list``. The ``ollamagate`` and ``ollamapower`` scripts
still exist as aliases for old muscle memory and service files.
"""

from __future__ import annotations

from pathlib import Path

import typer

from . import __version__
from .gate.__main__ import cli as gate_cli
from .power.__main__ import cli as power_cli
from .power.cli_common import tolerant_stdio

cli = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="UltraOllama - pool your PCs for Ollama and use them securely from anywhere",
)
cli.add_typer(gate_cli, name="gate", help="The secure remote door: pairing, devices, limits (was `ollamagate`)")
cli.add_typer(power_cli, name="power", help="The hub and its helpers: split big models across PCs (was `ollamapower`)")


config_cli = typer.Typer(no_args_is_help=True, help="The one config.toml both programs read")
cli.add_typer(config_cli, name="config")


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


@cli.command()
def version() -> None:
    """Print the UltraOllama version."""
    typer.echo(f"ultraollama {__version__}")


def main() -> None:
    tolerant_stdio()
    cli()


if __name__ == "__main__":
    main()
