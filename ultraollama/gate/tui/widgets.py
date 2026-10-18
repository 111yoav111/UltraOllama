"""The gate TUI's building blocks: the shared ones (``common/tui.py``) and its device dots."""

from __future__ import annotations

from rich.text import Text

from ...common.tui import ConfirmScreen, InputScreen, MessageScreen, ago, duration, t, ts

__all__ = ["ACTIVITY_DOT", "ConfirmScreen", "InputScreen", "MessageScreen", "ago", "duration", "t", "ts"]

ACTIVITY_DOT = {
    "streaming": Text("●", style="bold green"),
    "recent": Text("●", style="yellow"),
    "idle": Text("○", style="dim"),
    "suspended": Text("●", style="bold red"),
    "revoked": Text("✕", style="red"),
}
