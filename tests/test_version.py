"""The version has one source."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import ultraollama

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_single_sourced() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert "version" not in pyproject["project"]
    assert pyproject["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "ultraollama.__version__"}
    assert re.fullmatch(r"\d+\.\d+\.\d+", ultraollama.__version__)
