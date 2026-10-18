"""CLI output both programs share."""

from __future__ import annotations

import contextlib
import sys
from typing import TYPE_CHECKING

import typer

if TYPE_CHECKING:
    from ..config import Config


def show_notes(config: Config) -> None:
    """What the config loader translated from before UltraOllama (old names, old dirs), on stderr."""
    for note in config.notes:
        typer.secho(f"Note: {note}", fg=typer.colors.YELLOW, err=True)


# Characters the CLI prints (status icons, arrows, ellipses, warnings).
_CLI_CHARS = "…→↓↑✓⚠●·🟢"


def tolerant_stdio() -> None:
    """Replace, instead of crash on, characters stdout/stderr can't encode.

    Redirected output on Windows uses the ANSI code page (cp1252 and the like),
    which has no "→" or "✓": the first one printed raised ``UnicodeEncodeError``
    and the command died half-way. Streams that can encode them (UTF-8) are
    left alone.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = getattr(stream, "encoding", None)
        try:
            _CLI_CHARS.encode(encoding or "ascii")
            continue
        except (UnicodeEncodeError, LookupError):
            pass
        with contextlib.suppress(AttributeError, ValueError, OSError):
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
