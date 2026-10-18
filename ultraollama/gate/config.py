"""The gate reads the shared UltraOllama config (``ultraollama/config.py``).

Its sections are ``[gate]`` (OllamaGate's ``[server]``), ``[network]``,
``[tls]``, ``[pairing]``, ``[limits]``, ``[bans]``, ``[notify]``, ``[geoip]``
and ``[logging]``; it forwards to ``Config.gate_upstream``. Old OllamaGate
files, env vars and its old config dir still work (see ``load_config``).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..config import (
    SECTIONS,
    Config,
    ConfigError,
    GeoIPConfig,
    NotifyConfig,
    default_config_dir,
    is_loopback_host,
    validate_public_url,
)
from ..config import load_config as _load_config

__all__ = [
    "SECTIONS",
    "Config",
    "ConfigError",
    "GeoIPConfig",
    "NotifyConfig",
    "default_config_dir",
    "is_loopback_host",
    "load_config",
    "validate_public_url",
]


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> Config:
    """The shared config as the gate finds it (``OLLAMAGATE_CONFIG_DIR`` and OllamaGate's old dir still count)."""
    return _load_config(path, env, program="gate")
