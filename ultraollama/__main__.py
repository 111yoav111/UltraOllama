"""Command-line entry point for ``ultraollama``.

The two programs keep their own command trees under ``gate`` and ``power``,
exactly as they were, so ``ultraollama gate devices list`` is the old
``ollamagate devices list``. The ``ollamagate`` and ``ollamapower`` scripts
still exist as aliases for old muscle memory and service files.
"""

from __future__ import annotations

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


@cli.command()
def version() -> None:
    """Print the UltraOllama version."""
    typer.echo(f"ultraollama {__version__}")


def main() -> None:
    tolerant_stdio()
    cli()


if __name__ == "__main__":
    main()
