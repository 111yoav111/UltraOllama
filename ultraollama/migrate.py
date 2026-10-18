"""``ultraollama config migrate``: one config dir and one config.toml from OllamaGate's and OllamaPower's.

Nothing is moved or deleted: the old files are read, merged and written to the
new dir, and everything else in the old dirs (TLS certificates, the hub key,
the cluster token, state, logs) is copied next to it, keeping its permissions.
The old dirs stay as they were until the owner deletes them, so going back is
possible. A name that exists in both old dirs, or already in the new one, stops
the migration instead of overwriting anything.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .common.files import private_dir, write_private
from .config import SECTIONS, Config, ConfigError, apply_data, read_toml, translate_legacy

# Runtime dirs (admin sockets of a running process): never copied.
SKIP = {"config.toml", "run", "gate-run", "agent-run"}
# The stricter of two ban settings: fewer failures, longer windows and bans.
STRICTER = {"failures": min, "window_seconds": max, "ban_seconds": max, "max_ban_seconds": max}


@dataclass
class Plan:
    target: Path
    config: dict[str, dict[str, Any]] = field(default_factory=dict)
    copies: list[tuple[Path, Path]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _read(path: Path) -> dict[str, Any] | None:
    return read_toml(path) if path.is_file() else None


def merge_configs(gate: dict[str, Any] | None, power: dict[str, Any] | None) -> tuple[dict[str, Any], list[str]]:
    """Both old files in today's sections. They only meet in [ollama], [bans] and [logging]."""
    notes: list[str] = []
    merged: dict[str, dict[str, Any]] = {}
    sources = []
    if power is not None:
        data, n = translate_legacy(power)
        sources.append(("OllamaPower", data))
        notes += n
    if gate is not None:
        data, n = translate_legacy(gate, gate_file=True)
        sources.append(("OllamaGate", data))
        notes += n
    for who, data in sources:
        for section, values in data.items():
            if not isinstance(values, dict):
                raise ConfigError(f"{who}'s config.toml: [{section}] is not a table")
            target = merged.setdefault(section, {})
            for key, value in values.items():
                if key not in target or target[key] == value:
                    target[key] = value
                elif section == "bans" and key in STRICTER:
                    target[key] = STRICTER[key](target[key], value)
                    notes.append(f"bans.{key}: both files set it; kept the stricter value {target[key]!r}")
                else:  # [ollama]: OllamaPower's file knows where the real Ollama is now
                    notes.append(f"{section}.{key}: both files set it; kept OllamaPower's {target[key]!r}")
    return merged, notes


def plan(gate_dir: Path | None, power_dir: Path | None, target: Path) -> Plan:
    """What a migration would do. Raises ConfigError if it can't be done safely."""
    p = Plan(target)
    gate = _read(gate_dir / "config.toml") if gate_dir else None
    power = _read(power_dir / "config.toml") if power_dir else None
    p.config, p.notes = merge_configs(gate, power)
    if gate_dir is not None and gate_dir.is_dir():
        # An OllamaGate setup (even one without a config.toml) wants its gate: `ultraollama serve` runs it.
        p.config.setdefault("gate", {}).setdefault("enabled", True)
    cfg = Config(config_dir=target)
    apply_data(cfg, p.config)
    cfg.validate()  # the merged file must load
    if (target / "config.toml").exists():
        raise ConfigError(f"{target / 'config.toml'} already exists; nothing was changed")
    seen: dict[str, Path] = {}
    for old in (gate_dir, power_dir):
        if old is None or not old.is_dir():
            continue
        for entry in sorted(old.iterdir()):
            if entry.name in SKIP:
                continue
            if entry.name in seen:
                raise ConfigError(f"{entry.name} is in both {seen[entry.name].parent} and {old}; move one away first")
            if (target / entry.name).exists():
                raise ConfigError(f"{target / entry.name} already exists; nothing was changed")
            seen[entry.name] = entry
            p.copies.append((entry, target / entry.name))
    return p


def render(config: dict[str, dict[str, Any]]) -> str:
    """The merged settings as TOML, in the usual section order; unset keys keep their defaults."""
    lines = [
        "# UltraOllama configuration, written by `ultraollama config migrate`.",
        "# Only the settings the old files had are here; config.example.toml lists every key.",
    ]
    for section in SECTIONS:
        values = config.get(section)
        if values:
            lines += ["", f"[{section}]", *(f"{key} = {_toml(value)}" for key, value in values.items())]
    return "\n".join(lines) + "\n"


def _toml(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)  # JSON string escapes are valid TOML basic-string escapes
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    raise ConfigError(f"can't write {value!r} to TOML")


def apply(p: Plan) -> None:
    private_dir(p.target)
    for src, dst in p.copies:
        if src.is_dir():
            shutil.copytree(src, dst, symlinks=True, copy_function=shutil.copy2)
        else:
            shutil.copy2(src, dst, follow_symlinks=False)
    write_private(p.target / "config.toml", render(p.config).encode())
