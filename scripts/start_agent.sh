#!/usr/bin/env sh
# Start a helper (ultraollama agent): scripts/start_agent.sh --hub 192.168.1.10
# (or set hub.address in agent.toml). Uses ./.venv if it exists, else `ultraollama` on PATH.
set -e
here="$(cd "$(dirname "$0")/.." && pwd)"
if [ -x "$here/.venv/bin/ultraollama" ]; then
    exec "$here/.venv/bin/ultraollama" agent "$@"
fi
exec ultraollama agent "$@"
