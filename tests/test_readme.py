"""The README and docs/REFERENCE.md: every `uo` / `ultraollama` command they name exists, and every link resolves."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import typer.main

from ultraollama.__main__ import cli

ROOT = Path(__file__).resolve().parents[1]
DOCS = [ROOT / "README.md", ROOT / "docs" / "REFERENCE.md"]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    return {slug(h) for h in re.findall(r"^#{1,6} (.+)$", read(path), re.M)}


def test_named_commands_exist() -> None:
    root = typer.main.get_command(cli)
    seen = 0
    for doc in DOCS:
        for line in re.findall(r"(?:^\s*|`)(?:ultraollama|uo) ([a-z][a-z -]*)", read(doc), re.M):
            group = root
            for word in line.split():
                if word.startswith("-") or not hasattr(group, "commands"):  # options, or a leaf's arguments
                    break
                sub = group.commands.get(word)
                assert sub is not None, f"{doc.name} mentions unknown command: ultraollama {line.strip()}"
                group = sub
            seen += 1
    assert seen >= 100  # the command reference is really being checked


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_links_resolve(doc: Path) -> None:
    text = read(doc)
    for target in re.findall(r"\]\((?!https?:)([^)]+)\)", text):
        path, _, anchor = target.partition("#")
        file = (doc.parent / path).resolve() if path else doc
        assert file.exists(), target
        if anchor and file.suffix == ".md":
            assert anchor in anchors(file), target


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: p.name)
def test_images_exist(doc: Path) -> None:
    images = re.findall(r'<img src="(?!https?:)([^"]+)"', read(doc))
    assert images  # the README's banner, diagram and chart; the reference's split-mode picture
    for src in images:
        assert (doc.parent / src).exists(), src


def test_the_split_kept_every_section() -> None:
    headings = [h for doc in DOCS for h in re.findall(r"^## (.+)$", read(doc), re.M)]
    for needed in (
        "Quick start",
        "Upgrading from OllamaGate or OllamaPower",
        "Troubleshooting",
        "Helpers",
        "Split mode and the planner",
        "Network access",
        "Configuration",
        "Security considerations",
    ):
        assert needed in headings, needed
