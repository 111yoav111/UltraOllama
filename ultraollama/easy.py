"""The everyday commands, one word each: ``uo setup``, ``uo pair``, ``uo join``, ``uo status``, ``uo doctor``.

Each is a thin wrapper over the full command it names in its help (``ultraollama
power ...``, ``ultraollama gate ...``, ``ultraollama agent ...``), so there is one
code path per action and the long forms keep working exactly as before.

``uo setup`` also offers remote access: it switches the gate on in
``config.toml`` (and Tailscale as its network mode when the tailscale CLI is
installed), editing only those keys and checking the result loads before
keeping it.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import typer

from .config import ConfigError, load_config

ConfigOption = typer.Option(None, "--config", "-c", help="Path to config.toml", dir_okay=False)


def register(
    cli: typer.Typer, panel: str, names: tuple[str, ...] = ("setup", "pair", "join", "status", "doctor")
) -> None:
    for name in names:
        cli.command(name, rich_help_panel=panel)(globals()[name])


# ----- uo setup ------------------------------------------------------------------------


def setup(
    remote: bool | None = typer.Option(
        None, "--remote/--no-remote", help="Also reach your models from other devices (default: ask)"
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Don't ask before running the system commands"),
    config_path: Path | None = ConfigOption,
) -> None:
    """Set up this PC as the hub, in one go: config and keys, move Ollama, then check everything.

    The same as `ultraollama power init`, `ultraollama power setup` and `ultraollama doctor`.
    """
    from .power.__main__ import init
    from .power.__main__ import setup as power_setup

    _step("1/3 Config, cluster token and hub key")
    init(config_path=config_path, rotate_token=False)
    _step("2/3 Move Ollama to port 11435 and open the helpers' port")
    try:
        power_setup(yes=yes, print_only=False, config_path=config_path)
    except typer.Exit as exc:
        if exc.exit_code:
            typer.secho("Continuing; do the step above by hand, then run `uo doctor`.", fg=typer.colors.YELLOW)
    if remote is None:
        remote = typer.confirm(
            "\nUse your models from your phone or laptop too, away from home? (turns on the gate)", default=False
        )
    if remote:
        enable_remote(_config_file(config_path))
    _step("3/3 Check")
    code = run_doctor(config_path)
    typer.echo("\nNext: `uo serve` starts it." + (" Then `uo pair` pairs a device." if remote else ""))
    typer.echo("Add a helper PC: `uo pair --helper` here, then `uo join <code> --hub <this PC>` there.")
    raise typer.Exit(code)


def _step(title: str) -> None:
    typer.secho(f"\n== {title}", bold=True)


def _config_file(config_path: Path | None) -> Path:
    if config_path is not None:
        return config_path
    try:
        return load_config(None, program="power").config_dir / "config.toml"
    except ConfigError as exc:
        typer.secho(f"Config error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None


def enable_remote(path: Path, tailscale: bool | None = None) -> None:
    """Turn the gate on in ``path``; with the tailscale CLI installed, offer Tailscale as its network mode."""
    changes = {("gate", "enabled"): "true"}
    if tailscale is None:
        tailscale = shutil.which("tailscale") is not None and typer.confirm(
            "Tailscale is installed: use it for remote access? (no router ports, a real certificate)", default=True
        )
    if tailscale:
        changes[("network", "mode")] = '"tailscale"'
    if not set_values(path, changes):
        return
    typer.secho(f"Remote access is on in {path}.", fg=typer.colors.GREEN)
    if not tailscale:
        typer.echo(
            "Choose how devices reach this PC: network.mode in config.toml (tailscale, cloudflare, letsencrypt "
            "or direct). See the README's Network access section."
        )


def set_values(path: Path, changes: dict[tuple[str, str], str]) -> bool:
    """Set ``section.key = value`` (TOML literals) in a config file, keeping everything else as it is.

    The file must still load afterwards, or it is left unchanged and False is returned.
    """
    original = path.read_text(encoding="utf-8") if path.exists() else ""
    text = original
    for (section, key), value in changes.items():
        text = _set(text, section, key, value)
    path.write_text(text, encoding="utf-8")
    try:
        load_config(path, env={})
    except ConfigError as exc:
        path.write_text(original, encoding="utf-8")
        typer.secho(f"Left {path} unchanged: {exc}", fg=typer.colors.RED, err=True)
        return False
    return True


def _set(text: str, section: str, key: str, value: str) -> str:
    lines = text.splitlines(keepends=True)
    header = re.compile(rf"^\s*\[{re.escape(section)}\]\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if header.match(line.rstrip("\r\n"))), None)
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return f"{text}{sep}\n[{section}]\n{key} = {value}\n"
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    assignment = re.compile(rf"^\s*{re.escape(key)}\s*=")
    for i in range(start + 1, end):
        if assignment.match(lines[i]):
            # Keep a trailing comment, unless the old value was a string (a "#" may be inside it).
            old = lines[i].rstrip("\r\n")
            comment = re.search(r"\s+#.*$", old) if '"' not in old else None
            lines[i] = key + " = " + value + (comment.group(0) if comment else "") + "\n"
            return "".join(lines)
    lines.insert(start + 1, f"{key} = {value}\n")
    return "".join(lines)


# ----- uo pair / uo join ---------------------------------------------------------------


def pair(
    helper: bool = typer.Option(False, "--helper", help="Pair a helper PC instead of a device"),
    cancel: bool = typer.Option(False, "--cancel", help="Close the open pairing window"),
    config_path: Path | None = ConfigOption,
) -> None:
    """Pair a phone, laptop or browser (or with --helper, a helper PC): shows a code, a QR code and a link.

    The same as `ultraollama gate pair` and `ultraollama power nodes pair`.
    """
    if helper:
        from .power.__main__ import nodes_pair

        nodes_pair(config_path=config_path, address=None, cancel=cancel)
    else:
        from .gate.__main__ import pair as gate_pair

        gate_pair(config_path=config_path, method=[], ttl=None, wait=not cancel, cancel=cancel)


def join(
    code: str = typer.Argument(..., help="The code or link `uo pair --helper` showed on the hub"),
    hub: str = typer.Option("", "--hub", help="The hub's address (needed with a code; a link has it)"),
    no_tui: bool = typer.Option(False, "--no-tui", help="Run headless with plain logs"),
) -> None:
    """Make this PC a helper of a hub, with the code or link from the hub. Next time: `uo agent`.

    The same as `ultraollama agent --join <code> --hub <address>`.
    """
    from .power.agent.cli import run_agent

    run_agent(hub=hub, join=code, no_tui=no_tui)


# ----- uo status / uo doctor -----------------------------------------------------------


def status(config_path: Path | None = ConfigOption) -> None:
    """What runs on this PC: the hub, its helpers and models, and the gate if it is on.

    The same as `ultraollama power status` and `ultraollama gate status`.
    """
    from .power.__main__ import status as hub_status

    code = 0
    try:
        hub_status(config_path=config_path, as_json=False, watch=False)
    except typer.Exit as exc:
        code = exc.exit_code
    if _gate_enabled(config_path):
        from .gate.__main__ import status as gate_status

        typer.secho("\nRemote access (the gate)", bold=True)
        try:
            gate_status(config_path=config_path)
        except typer.Exit as exc:
            code = code or exc.exit_code
    raise typer.Exit(code)


def _gate_enabled(config_path: Path | None) -> bool:
    try:
        return load_config(config_path, program="power").gate.enabled
    except ConfigError:
        return False


def doctor(config_path: Path | None = ConfigOption) -> None:
    """Check the whole setup and say how to fix anything wrong.

    The same as `ultraollama power doctor`, plus `ultraollama gate doctor` when the gate is on.
    """
    raise typer.Exit(run_doctor(config_path))


def run_doctor(config_path: Path | None) -> int:
    from .common.doctor import report
    from .gate import doctor as gate_doc
    from .power import doctor as power_doc

    try:
        config = load_config(config_path, program="power")
    except ConfigError as exc:
        typer.secho(f"Config error: {exc}", fg=typer.colors.RED, err=True)
        return 2
    findings = power_doc.run_all(config)
    if config.gate.enabled:
        seen = {f.title for f in findings}
        findings += [f for f in gate_doc.run_all(config, config_path, with_hub=True) if f.title not in seen]
    return report(findings)


# ----- uo, on its own ------------------------------------------------------------------

EVERYDAY = [
    ("uo setup", "set this PC up as the hub (once)"),
    ("uo serve", "run it"),
    ("uo pair [--helper]", "pair a phone, laptop or browser (or a helper PC)"),
    ("uo join <code> --hub <ip>", "make this PC a helper"),
    ("uo status", "what is running, helpers and models"),
    ("uo doctor", "check everything, with fixes"),
    ("uo power models suggest", "which models your PCs can run together, and how fast"),
]


def next_steps() -> list[str]:
    """What `uo` alone prints: where this PC is in the setup, the next step, and the everyday commands."""
    from . import __version__
    from .power.doctor import ollama_version, who_answers

    lines = [f"UltraOllama {__version__}: pool your PCs into one Ollama, and use it securely from anywhere.", ""]
    try:
        config = load_config(None, program="power")
    except ConfigError as exc:
        return [*lines, f"Your config.toml has a problem: {exc}", "Fix it, or run `uo doctor` for details."]
    base = config.config_dir
    if (base / "config.toml").exists() or (base / "hub_key.pem").exists():
        front = who_answers(config.frontdoor_url)
        if front == "ollamapower":
            remote = (
                "`uo pair` pairs a phone or laptop" if config.gate.enabled else "`uo setup --remote` adds remote access"
            )
            step = f"It is running: `uo status` shows what it does; {remote}."
        elif front == "ollama":
            step = "Ollama still has port 11434: `uo setup` moves it next door, then `uo serve`."
        elif ollama_version(config.ollama.url) is not None:
            step = "Start it: `uo serve`."
        else:
            step = "Ollama isn't answering: start it, then `uo serve` (`uo doctor` checks it all)."
    elif (base / "agent.toml").exists() or (base / "known_hub").exists():
        step = "This PC is a helper: `uo agent` lends it to the hub."
    else:
        step = (
            "Not set up yet. On the PC with Ollama: `uo setup`, then `uo serve`.\n"
            "           On a PC that should help: `uo join <code> --hub <hub address>` "
            "(the code from `uo pair --helper` on the hub)."
        )
    width = max(len(c) for c, _ in EVERYDAY) + 2
    lines += [f"Next step: {step}", "", "Everyday commands:"]
    lines += [f"  {command:{width}}{what}" for command, what in EVERYDAY]
    return [*lines, "", "All commands: uo --help"]
