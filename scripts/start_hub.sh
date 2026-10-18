#!/usr/bin/env sh
# Start this PC's part of the pool: `ultraollama serve` (the hub, plus the gate if enabled).
# Uses ./.venv if it exists (a source checkout), else the `ultraollama` on PATH (pipx).
# Extra arguments go to `ultraollama serve`, e.g. --no-tui.
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
if [ -x "$here/.venv/bin/ultraollama" ]; then
    exec "$here/.venv/bin/ultraollama" serve "$@"
fi
exec ultraollama serve "$@"
