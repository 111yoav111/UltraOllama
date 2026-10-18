"""Every import in the package resolves, including the ones inside functions.

Imports inside functions only fail when that code path runs (a key in the TUI,
a rare CLI flag); moving modules around during the merge made that easy to miss.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

import ultraollama

ROOT = Path(ultraollama.__file__).parent
MODULES = sorted(ROOT.rglob("*.py"))


def _package_of(path: Path) -> str:
    parts = path.relative_to(ROOT.parent).with_suffix("").parts
    return ".".join(parts if path.name == "__init__.py" else parts[:-1]).removesuffix(".__init__")


@pytest.mark.parametrize("path", MODULES, ids=lambda p: str(p.relative_to(ROOT.parent)))
def test_every_import_resolves(path: Path):
    package = _package_of(path)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.ImportFrom) or not node.level:
            continue
        base = importlib.util.resolve_name("." * node.level + (node.module or ""), package)
        spec = importlib.util.find_spec(base)
        assert spec is not None, f"line {node.lineno}: no module {base}"
        if node.module is None:  # from . import x: each x is a submodule or a name in the package
            for alias in node.names:
                name = f"{base}.{alias.name}"
                assert importlib.util.find_spec(name) is not None or hasattr(
                    importlib.import_module(base), alias.name
                ), f"line {node.lineno}: no {name}"
