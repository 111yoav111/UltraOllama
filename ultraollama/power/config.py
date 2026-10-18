"""The hub reads the shared UltraOllama config (``ultraollama/config.py``).

Its sections are ``[ollama]``, ``[hub]``, ``[control]``, ``[llamacpp]``,
``[split]``, ``[planner]``, ``[bans]`` and ``[logging]``. Old OllamaPower
files (``control.ban_*``), env vars and its old config dir still work. The
shared cluster token is a secret and never lives here: it is read from the
environment or the owner-only ``.env`` next to config.toml.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..config import (
    ENV_PREFIX,
    SECTIONS,
    Config,
    ConfigError,
    ControlConfig,
    _apply,
    apply_env,
    is_loopback_host,
    read_toml,
    resolve_config_dir,
    section_keys,
)
from ..config import load_config as _load_config

__all__ = [
    "ENV_PREFIX",
    "SECTIONS",
    "Config",
    "ConfigError",
    "ControlConfig",
    "_apply",
    "apply_env",
    "default_config_dir",
    "is_loopback_host",
    "load_config",
    "read_toml",
    "section_keys",
]


def default_config_dir() -> Path:
    """The dir the hub and a helper use (OllamaPower's old one until the owner migrates)."""
    return resolve_config_dir("power")[0]


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> Config:
    """The shared config as the hub finds it (``OLLAMAPOWER_CONFIG_DIR`` and OllamaPower's old dir still count)."""
    return _load_config(path, env, program="power")
