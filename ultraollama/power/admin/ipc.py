"""OllamaPower's end of the shared admin channel (``common/ipc.py``).

The hub keeps its live state in memory, so CLI commands such as
``ultraollama power status`` must talk to the running process; a helper on the
same machine has its own channel (``name="agent-run"``).
"""

from __future__ import annotations

from pathlib import Path

from ...common import ipc as _ipc
from ...common.ipc import MAX_MESSAGE, AdminError, ControlServer, Handler, NotRunning, run_dir

LABEL = "the UltraOllama hub"

__all__ = [
    "MAX_MESSAGE",
    "AdminError",
    "ControlClient",
    "ControlServer",
    "NotRunning",
    "run_dir",
    "start_control_server",
]


class ControlClient(_ipc.ControlClient):
    """Synchronous client used by the CLI."""

    def __init__(self, config_dir: Path, timeout: float = 10.0, name: str = "run") -> None:
        super().__init__(config_dir, timeout, name=name, label=LABEL if name == "run" else "the UltraOllama helper")


async def start_control_server(config_dir: Path, handler: Handler, name: str = "run") -> ControlServer:
    """Start the channel. Raises ``RuntimeError`` if another instance runs or the directory is unsafe."""
    return await _ipc.start_control_server(config_dir, handler, name=name)
