"""The one README: every `ultraollama ...` command it names exists, and every in-page link resolves."""

from __future__ import annotations

import re
from pathlib import Path

import typer.main

from ultraollama.__main__ import cli

README = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")


def test_readme_commands_exist() -> None:
    root = typer.main.get_command(cli)
    seen = 0
    for line in re.findall(r"(?:^\s*|`)(?:ultraollama|uo) ([a-z][a-z -]*)", README, re.M):
        group = root
        for word in line.split():
            if word.startswith("-") or not hasattr(group, "commands"):  # options, or a leaf's arguments
                break
            sub = group.commands.get(word)
            assert sub is not None, f"README mentions unknown command: ultraollama {line.strip()}"
            group = sub
        seen += 1
    assert seen >= 100  # the command reference is really being checked


def test_readme_anchors_resolve() -> None:
    def slug(heading: str) -> str:
        return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")

    anchors = {slug(h) for h in re.findall(r"^#{1,6} (.+)$", README, re.M)}
    for target in re.findall(r"\]\(#([^)]+)\)", README):
        assert target in anchors, target


def test_readme_files_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    links = re.findall(r"\]\((?!https?:|#)([^)#]+)", README)
    images = re.findall(r'<img src="(?!https?:)([^"]+)"', README)
    assert images  # the banner, the diagram and the chart
    for target in links + images:
        assert (root / target).exists(), target
