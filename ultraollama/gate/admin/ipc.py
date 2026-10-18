"""OllamaGate's end of the shared admin channel (``common/ipc.py``).

All state lives in the server's memory, so CLI commands such as
``ollamagate devices revoke`` must talk to the running process, over a
channel that is never reachable from the network and where the secret never
crosses the wire (challenge-response, HMAC proof on every reply).
"""

from __future__ import annotations

from pathlib import Path

from ...common import ipc as _ipc
from ...common.ipc import MAX_MESSAGE, MAX_UNIX_PATH, AdminError, ControlServer, Handler, NotRunning, run_dir

LABEL = "OllamaGate"

__all__ = [
    "MAX_MESSAGE",
    "MAX_UNIX_PATH",
    "AdminError",
    "ControlClient",
    "ControlServer",
    "NotRunning",
    "run_dir",
    "start_control_server",
]


class ControlClient(_ipc.ControlClient):
    """Synchronous client used by the CLI."""

    def __init__(self, config_dir: Path, timeout: float = 10.0) -> None:
        super().__init__(config_dir, timeout, label=LABEL)


async def start_control_server(config_dir: Path, handler: Handler) -> ControlServer:
    """Start the channel. Raises ``RuntimeError`` if another instance runs or the directory is unsafe."""
    return await _ipc.start_control_server(config_dir, handler, instance="OllamaGate instance")
