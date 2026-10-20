"""CLI output both programs share."""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import typer

if TYPE_CHECKING:
    from ..config import Config


def show_notes(config: Config) -> None:
    """What the config loader translated from before UltraOllama (old names, old dirs), on stderr."""
    for note in config.notes:
        typer.secho(f"Note: {note}", fg=typer.colors.YELLOW, err=True)


def load_or_exit(loader: Callable[..., Config], *args: Any, **kwargs: Any) -> Config:
    """``loader(*args, **kwargs)``, its notes shown; a config error is printed and exits with code 2."""
    from ..config import ConfigError

    try:
        config = loader(*args, **kwargs)
    except ConfigError as exc:
        typer.secho(f"Config error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    show_notes(config)
    return config


def admin_call(client: Callable[[], Any], cmd: str, start: str, **args: Any) -> Any:
    """Run ``cmd`` over a running program's admin channel (``client()`` opens it).

    Not running exits with code 3 and says how to start it (``start``); a refused command exits with code 1.
    """
    from .ipc import AdminError, NotRunning

    try:
        with client() as channel:
            return channel.call(cmd, **args)
    except NotRunning as exc:
        typer.secho(f"{exc}. Start it with `{start}`.", fg=typer.colors.RED, err=True)
        raise typer.Exit(3) from None
    except AdminError as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None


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
