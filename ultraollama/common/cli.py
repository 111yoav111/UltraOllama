"""CLI output both programs share."""

from __future__ import annotations

from typing import TYPE_CHECKING

import typer

if TYPE_CHECKING:
    from ..config import Config


def show_notes(config: Config) -> None:
    """What the config loader translated from before UltraOllama (old names, old dirs), on stderr."""
    for note in config.notes:
        typer.secho(f"Note: {note}", fg=typer.colors.YELLOW, err=True)
