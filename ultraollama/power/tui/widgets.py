"""The hub and agent TUIs' building blocks: the shared ones (``common/tui.py``) plus
helper status dots, meters and key fingerprints.
"""

from __future__ import annotations

from rich.text import Text

from ...common.ollama_client import human_bytes  # noqa: F401
from ...common.textsafe import safe
from ...common.tui import ConfirmScreen, InputScreen, MessageScreen, ago, duration, t, ts  # noqa: F401 - re-exported
from ..cli_common import gb as gib  # noqa: F401


def fingerprint_text(fp_hex: str | None) -> Text:
    """A key fingerprint in full, on two lines: the owner compares it, so it is never shortened."""
    from ..agent.pinning import fingerprint_lines

    return Text("\n".join(safe(line) for line in fingerprint_lines(fp_hex)) if fp_hex else "-")


# Helper status dots (README legend: 🟢 lending · 🟡 paused · 🔴 offline · ⚠ incompatible).
STATUS_DOT = {
    "lending": Text("●", style="bold green"),
    "yielding": Text("●", style="yellow"),
    "paused": Text("●", style="yellow"),
    "offline": Text("●", style="bold red"),
    "incompatible": Text("⚠", style="bold red"),
}


def bar(used: float, total: float, width: int = 24) -> Text:
    """A text meter: green, yellow from 75 %, red from 90 %."""
    frac = 0.0 if total <= 0 else min(1.0, max(0.0, used / total))
    filled = round(frac * width)
    style = "green" if frac < 0.75 else "yellow" if frac < 0.9 else "red"
    return Text.assemble(("█" * filled, style), ("░" * (width - filled), "dim"), f" {frac * 100:3.0f}%")
