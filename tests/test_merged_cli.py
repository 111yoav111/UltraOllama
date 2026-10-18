"""The merged ``ultraollama`` CLI still runs every former command, and the old names still work."""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import click
import pytest
import typer.main
from typer.testing import CliRunner

from ultraollama import __version__
from ultraollama.__main__ import cli
from ultraollama.gate.__main__ import cli as gate_cli
from ultraollama.gate.service import _serve_command
from ultraollama.power.__main__ import cli as power_cli

ROOT = Path(__file__).resolve().parent.parent


def _paths(group: click.Command, prefix: tuple[str, ...] = ()) -> set[tuple[str, ...]]:
    """Every command path under ``group``, e.g. ``("devices", "list")``."""
    out = {prefix}
    for name, sub in getattr(group, "commands", {}).items():
        out |= _paths(sub, (*prefix, name))
    return out


@pytest.mark.parametrize("name, old", [("gate", gate_cli), ("power", power_cli)])
def test_every_former_command_exists_under_its_group(name, old):
    merged = typer.main.get_command(cli).commands[name]
    before = _paths(typer.main.get_command(old))
    assert len(before) > 10
    assert _paths(merged) == before


def test_version_and_help():
    runner = CliRunner()
    result = runner.invoke(cli, ["version"])
    assert result.exit_code == 0 and result.output.strip() == f"ultraollama {__version__}"
    result = runner.invoke(cli, ["--help"])
    assert result.exit_code == 0 and "gate" in result.output and "power" in result.output


def test_alias_scripts_point_at_the_old_command_trees():
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert scripts == {
        "ultraollama": "ultraollama.__main__:main",
        "uo": "ultraollama.__main__:main",
        "ollamagate": "ultraollama.gate.__main__:main",
        "ollamapower": "ultraollama.power.__main__:main",
    }


@pytest.mark.parametrize("module, expect", [("ollamagate", "devices"), ("ollamapower", "nodes")])
def test_python_dash_m_old_names_still_work(module, expect):
    # Services installed by OllamaGate run `python -m ollamagate serve --no-tui`.
    out = subprocess.run(
        [sys.executable, "-m", module, "--help"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        cwd=ROOT,
        check=True,
        env={**os.environ, "PYTHONUTF8": "1"},  # Windows pipes default to the ANSI code page
    )
    assert expect in out.stdout


def test_new_services_run_the_new_module():
    cmd = _serve_command(None, python="python3")
    assert cmd[:3] == ["python3", "-m", "ultraollama.gate"] and cmd[3:] == ["serve", "--no-tui"]
