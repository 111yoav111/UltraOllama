"""Command-line entry point.

``serve`` runs the proxy. Every other command talks to the running server
over the local-only admin channel (see ``admin/ipc.py``), because all state
lives in the server's memory.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer

from ..common.textsafe import safe
from .config import Config, ConfigError, load_config

cli = typer.Typer(add_completion=False, no_args_is_help=True, help="OllamaGate - secure pairing proxy for Ollama")
devices_cli = typer.Typer(no_args_is_help=True, help="Manage paired devices")
cli.add_typer(devices_cli, name="devices")

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

ConfigOption = typer.Option(None, "--config", "-c", help="Path to config.toml", exists=True, dir_okay=False)


def _load(config_path: Path | None) -> Config:
    from ..common.cli import show_notes

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        typer.secho(f"Config error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    show_notes(config)
    return config


def _call(config_path: Path | None, cmd: str, **args: Any) -> Any:
    from .admin.ipc import AdminError, ControlClient, NotRunning

    config = _load(config_path)
    try:
        with ControlClient(config.config_dir) as client:
            return client.call(cmd, **args)
    except NotRunning as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(3) from None
    except AdminError as exc:
        typer.secho(f"Error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None


def _ts(value: float | None) -> str:
    if value is None:
        return "-"
    return dt.datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")


# ----- serve -------------------------------------------------------------------------


@cli.command()
def serve(
    config_path: Path | None = ConfigOption,
    no_tui: bool = typer.Option(False, "--no-tui", help="Run headless (manage it with the CLI commands)"),
    allow_root: bool = typer.Option(False, "--allow-root", help="Run even as root/Administrator (not recommended)"),
) -> None:
    """Run the proxy server with the admin TUI (or headless with --no-tui)."""
    from collections import deque

    config = _load(config_path)
    refuse_root(allow_root)
    log_lines: deque[str] = deque(maxlen=200)
    configure_logging(no_tui, log_lines)
    gate = prepare(config, no_tui, log_lines)
    if no_tui:
        gate.print_banner()

    async def main() -> None:
        running = await gate.start()
        try:
            if not no_tui:
                from .tui.app import GateTUI

                tui = GateTUI(
                    gate.admin,
                    services=running.server_task,
                    warnings=gate.warnings,
                    log_lines=log_lines,
                    ollama_url=config.gate_upstream,
                )
                await run_tui_or_go_headless(
                    tui, gate.server, running.server_task, log_lines, "ultraollama gate devices ..."
                )
            await running.server_task
        finally:
            await running.stop()

    asyncio.run(main())


def refuse_root(allow_root: bool) -> None:
    from . import service as _service

    if _service.running_as_admin() and not allow_root:
        typer.secho(
            "Refusing to run as root/Administrator: run UltraOllama as a normal user "
            "(or pass --allow-root if you really must, e.g. inside a container).",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(2)


async def run_tui_or_go_headless(tui: Any, server: Any, server_task: Any, log_lines: Any, cli_hint: str) -> None:
    """Run ``tui``; if it dies on its own, keep serving headless (devices live in memory)."""
    crashed = None
    try:
        await tui.run_async()
    except Exception as exc:  # noqa: BLE001
        crashed = exc
    if tui.quit_confirmed or server_task.done():
        server.should_exit = True  # the owner quit (or the server already stopped)
        return
    # The TUI died on its own. Devices live in memory, so stopping the server
    # would disconnect everyone: keep serving headless instead.
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, force=True)
    for line in log_lines:
        typer.echo(line, err=True)
    typer.secho(
        f"The admin TUI stopped unexpectedly ({crashed!r}); the server keeps running headless. "
        f"Use the CLI commands ({cli_hint}) or Ctrl+C to stop.",
        fg=typer.colors.RED,
        err=True,
    )


@dataclass
class Gate:
    """A prepared gate: config checked, TLS ready, its socket bound. ``start()`` serves."""

    config: Config
    state: Any
    app: Any
    server: Any
    sock: Any
    admin: Any
    tls_info: Any
    fingerprint: str | None
    warnings: list[str]
    network_notes: list[str]

    def print_banner(self) -> None:
        from urllib.parse import urlsplit

        from .config import is_loopback_host
        from .server.tls import format_fingerprint

        typer.echo(f"UltraOllama gate listening on {self.config.base_url}")
        for note in self.network_notes:
            typer.echo(f"  {note}")
        if self.tls_info:
            typer.echo(f"TLS certificate SHA-256: {format_fingerprint(self.tls_info.fingerprint)}")
        if is_loopback_host(urlsplit(self.config.base_url).hostname or ""):
            self.warnings.append(
                "gate.public_url is not set: pairing links point at loopback; phones can't reach them."
            )
        for w in self.warnings:
            typer.secho(f"WARNING: {w}", fg=typer.colors.RED, err=True)
        typer.echo("Pair a device with:  ultraollama gate pair")

    async def start(self) -> RunningGate:
        from . import notify
        from .admin.ipc import start_control_server

        try:
            control = await start_control_server(self.config.config_dir, self.admin.dispatch)
        except (RuntimeError, OSError) as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(1) from None
        server_task = asyncio.ensure_future(self.server.serve(sockets=[self.sock]))
        upkeep = asyncio.ensure_future(_maintenance(self.config, self.server, self.tls_info))
        notifier = notify.attach(self.state, self.config.notify)
        notify_task = asyncio.ensure_future(notifier.run()) if notifier else None
        return RunningGate(server_task, [upkeep, *([notify_task] if notify_task else [])], control)


@dataclass
class RunningGate:
    server_task: Any
    background: list[Any]
    control: Any

    async def stop(self) -> None:
        for task in self.background:
            task.cancel()
        await self.control.close()


def prepare(config: Config, no_tui: bool, log_lines: Any, upstream_transport: Any = None, ban_list: Any = None) -> Gate:
    """Everything before serving; exits with a clear message on bad TLS, GeoIP or network setup.

    ``upstream_transport`` is the in-process hop to the hub and ``ban_list`` the hub's, when both run
    in one process (``ultraollama serve``).
    """
    from . import doctor, geoip
    from .admin.service import Admin
    from .network import apply_network_mode
    from .server.app import create_app
    from .server.runner import build_server, prepare_tls
    from .state import State

    try:
        network_notes = apply_network_mode(config).notes
    except ConfigError as exc:
        typer.secho(f"Network setup error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    for note in network_notes:
        log_lines.append(f"network: {note}")
    state = State(config.logging.audit_size, config.logging.request_log_size, bans=ban_list)
    try:
        state.geo = geoip.load(config.geoip)
    except (OSError, ValueError) as exc:  # fail closed: country rules must not silently vanish
        typer.secho(f"GeoIP database error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    try:
        tls_info = prepare_tls(config)
    except (OSError, ValueError) as exc:  # missing/unreadable/invalid certificate or key
        typer.secho(f"TLS setup error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    # Only a self-signed certificate is pinned in pairing links; CA-issued ones
    # (Tailscale, Let's Encrypt) are renewed and reloaded, so a pin would go stale.
    fingerprint = tls_info.fingerprint if tls_info and config.tls.mode == "self-signed" else None

    warnings = [f"{f.title}. {f.fix}" for f in doctor.check_ollama_binding(config) if f.level != "ok"]
    if upstream_transport is None:
        from ..power.doctor import who_answers

        if who_answers(config.gate_upstream) == "ollamapower":
            # Over a socket the hub can't tell devices from this PC's own clients.
            warnings.append(
                "The gate forwards to a hub running in another process: devices' split rights and @hub/@split "
                "model classes don't apply. Run them in one process: `uo serve --gate`."
            )

    client_ca = None
    if config.tls.client_certs:
        from .server.tls import ClientCA

        client_ca = ClientCA()
    app = create_app(config, state, fingerprint=fingerprint, client_ca=client_ca, upstream_transport=upstream_transport)
    try:
        server = build_server(config, app, state, tls_info, own_logging=no_tui, client_ca=client_ca)
    except (OSError, ValueError) as exc:  # e.g. certificate and key don't match
        typer.secho(f"TLS setup error: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from None
    admin = Admin(state, config, fingerprint)
    # Bind now, so "address in use" is reported before any TUI takes over the terminal.
    try:
        sock = server.config.bind_socket()
    except SystemExit:  # uvicorn logs why and exits; with the TUI that log is still in memory
        if not no_tui:
            for line in log_lines:
                typer.echo(line, err=True)
        raise typer.Exit(1) from None
    return Gate(config, state, app, server, sock, admin, tls_info, fingerprint, warnings, network_notes)


async def _maintenance(config: Config, server: Any, tls_info: Any) -> None:
    """Background upkeep while serving: renew and hot-reload certificates."""
    from .server.tls import CertReloader

    log = logging.getLogger("ollamagate")
    reloader = CertReloader(server.config.ssl, tls_info.cert_path, tls_info.key_path) if tls_info else None
    last_renewal = time.monotonic()
    while True:
        await asyncio.sleep(60)
        uses_tailscale_cert = config.tls.cert_file == str(config.config_dir / "tls" / "tailscale.crt")
        if uses_tailscale_cert and time.monotonic() - last_renewal > 86400:
            last_renewal = time.monotonic()
            from .network import tailscale_cert, tailscale_info

            try:  # tailscale renews only when needed; cheap to ask daily
                await asyncio.to_thread(lambda: tailscale_cert(tailscale_info(), config.config_dir / "tls"))
            except Exception as exc:  # noqa: BLE001 - upkeep must keep running
                log.warning("tailscale certificate renewal failed: %s", exc)
        try:
            if reloader is not None and reloader.check():
                log.info("TLS certificate changed on disk; reloaded without restarting")
        except Exception as exc:  # noqa: BLE001 - upkeep must keep running
            log.warning("certificate reload check failed: %s", type(exc).__name__)


def configure_logging(headless: bool, log_lines: Any) -> None:
    """Headless: log to stderr. With the TUI: keep recent lines in memory instead,
    because writing to the terminal would corrupt the TUI."""
    if headless:
        logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, force=True)
    else:
        handler = _BufferHandler(log_lines)
        handler.setFormatter(logging.Formatter(LOG_FORMAT, "%H:%M:%S"))
        logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # httpx/httpcore log every request URL at INFO. Notification URLs contain secrets
    # (the Telegram bot token, the ntfy topic), so keep those loggers quiet.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class _BufferHandler(logging.Handler):
    def __init__(self, lines: Any) -> None:
        super().__init__()
        self.lines = lines

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:  # noqa: BLE001 - logging must never raise
            self.handleError(record)


# ----- pairing -------------------------------------------------------------------------


@cli.command()
def pair(
    config_path: Path | None = ConfigOption,
    method: list[str] = typer.Option(
        [], "--method", "-m", help="Pairing method(s) to enable: code, qr, link (default: all)"
    ),
    ttl: int | None = typer.Option(None, "--ttl", help="Window lifetime in seconds (default from config)"),
    wait: bool = typer.Option(True, "--wait/--no-wait", help="Wait until a device pairs or the window closes"),
    cancel: bool = typer.Option(False, "--cancel", help="Close the currently open pairing window"),
) -> None:
    """Open a pairing window and show the code, QR and link."""
    from . import qr

    if cancel:
        result = _call(config_path, "pairing.cancel")
        typer.echo("Pairing window closed." if result["cancelled"] else "No pairing window was open.")
        return
    info = _call(config_path, "pairing.open", methods=method or None, ttl=ttl)
    typer.echo()
    if info.get("warning"):
        typer.secho(f"  WARNING: {info['warning']}\n", fg=typer.colors.YELLOW)
    if info.get("code"):
        typer.secho("  Pairing code:  ", nl=False)
        typer.secho(info["code"], bold=True)
        typer.echo(f"  Open {info['pair_url']} on the device and type it in.\n")
    if info.get("qr_url"):
        typer.echo(qr.render_text(info["qr_url"]))
        typer.echo("  Scan with the phone's camera.\n")
    if info.get("link_url"):
        typer.echo(f"  Pairing link:  {info['link_url']}\n")
    if info.get("fingerprint"):
        from .server.tls import format_fingerprint

        typer.echo(f"  Certificate SHA-256: {format_fingerprint(info['fingerprint'])}\n")
    if not wait:
        return
    try:
        while True:
            status = _call(config_path, "pairing.status", window_id=info["window_id"])
            if status["state"] != "open":
                break
            left = max(0, int(status["expires_at"] - time.time()))
            typer.echo(f"\r  Waiting for a device... {left // 60}:{left % 60:02d} left  ", nl=False)
            time.sleep(1)
    except KeyboardInterrupt:
        _call(config_path, "pairing.cancel", window_id=info["window_id"])
        status = _call(config_path, "pairing.status", window_id=info["window_id"])
    typer.echo()
    if status["state"] == "used" and status.get("device"):
        d = status["device"]
        typer.secho(
            f"  Paired: {safe(d['name'])} ({d['id'][:8]}) from {safe(d['last_ip'] or 'unknown address')}",
            fg=typer.colors.GREEN,
        )
    else:
        typer.secho(f"  Pairing window {status['state']}.", fg=typer.colors.YELLOW)
        raise typer.Exit(1)


# ----- devices -------------------------------------------------------------------------


@devices_cli.command("list")
def devices_list(config_path: Path | None = ConfigOption) -> None:
    """List paired devices."""
    devices = _call(config_path, "devices.list")
    if not devices:
        typer.echo("No devices paired. Run `ultraollama gate pair`.")
        return
    typer.echo(f"{'ID':10} {'NAME':24} {'STATUS':10} {'VIA':5} {'LAST IP':40} LAST SEEN")
    for d in devices:
        typer.echo(
            f"{d['id'][:8]:10} {safe(d['name'])[:24]:24} {d['status']:10} {d['paired_via']:5} "
            f"{safe(d['last_ip'] or '-'):40} {_ts(d['last_seen'])}"
        )


def _print_device(d: dict[str, Any]) -> None:
    rows = [
        ("ID", d["id"]),
        ("Name", safe(d["name"])),
        ("Status", d["status"]),
        ("Paired via", f"{d['paired_via']} at {_ts(d['paired_at'])}"),
        (
            "Last seen",
            f"{_ts(d['last_seen'])} from {safe(d['last_ip'] or '-')}"
            + (f" ({safe(d['last_country'])})" if d.get("last_country") else ""),
        ),
        ("User agent", safe(d["user_agent"] or "-")),
        ("Token", d["token_prefix"]),
        ("Token expires", _ts(d["token_expires_at"]) if d["token_expires_at"] else "never"),
        ("Token rotated", _ts(d["token_rotated_at"])),
        ("Client cert", f"required (SHA-256 {d['client_cert']}…)" if d.get("client_cert") else "none"),
        ("Model management", "allowed" if d["allow_model_management"] else "blocked"),
        ("Active streams", str(d["active_streams"])),
        ("Lend bonus today", f"+{d.get('lend_bonus_today', 0)} tokens (its PC lends compute)"),
        ("Notes", safe(d["notes"] or "-")),
    ]
    for label, value in rows:
        typer.echo(f"{label + ':':18} {value}")
    if d["ip_history"]:
        typer.echo("IP history:")
        for h in d["ip_history"]:
            typer.echo(f"  {safe(h['ip']):40} x{h['count']:<5} {_ts(h['first_seen'])} .. {_ts(h['last_seen'])}")


@devices_cli.command("show")
def devices_show(device_id: str, config_path: Path | None = ConfigOption) -> None:
    """Show everything known about a device."""
    _print_device(_call(config_path, "devices.show", ref=device_id))


@devices_cli.command("rename")
def devices_rename(device_id: str, name: str, config_path: Path | None = ConfigOption) -> None:
    """Rename a device."""
    d = _call(config_path, "devices.rename", ref=device_id, name=name)
    typer.echo(f"Renamed to {safe(d['name'])!r}.")


@devices_cli.command("notes")
def devices_notes(device_id: str, notes: str, config_path: Path | None = ConfigOption) -> None:
    """Set free-text notes on a device."""
    _call(config_path, "devices.notes", ref=device_id, notes=notes)
    typer.echo("Notes saved.")


@devices_cli.command("revoke")
def devices_revoke(
    device_id: str,
    config_path: Path | None = ConfigOption,
    yes: bool = typer.Option(False, "--yes", "-y", help="Don't ask for confirmation"),
) -> None:
    """Revoke a device (it must pair again). Cuts its active streams."""
    if not yes:
        typer.confirm(f"Revoke device {device_id}?", abort=True)
    d = _call(config_path, "devices.revoke", ref=device_id)
    typer.echo(f"Revoked {safe(d['name'])!r}.")


@devices_cli.command("rotate")
def devices_rotate(
    device_id: str,
    config_path: Path | None = ConfigOption,
    grace: int = typer.Option(0, "--grace", help="Seconds the old token keeps working"),
) -> None:
    """Issue a new token for a device (shown once)."""
    result = _call(config_path, "devices.rotate", ref=device_id, grace_seconds=grace)
    typer.echo(f"New token for {safe(result['device']['name'])!r} (shown once):")
    typer.secho(result["token"], bold=True)
    if grace:
        typer.echo(f"The old token keeps working for {grace} seconds.")


@devices_cli.command("suspend")
def devices_suspend(device_id: str, config_path: Path | None = ConfigOption) -> None:
    """Temporarily block a device without deleting it."""
    d = _call(config_path, "devices.suspend", ref=device_id)
    typer.echo(f"Suspended {safe(d['name'])!r}.")


@devices_cli.command("resume")
def devices_resume(device_id: str, config_path: Path | None = ConfigOption) -> None:
    """Resume a suspended device."""
    d = _call(config_path, "devices.resume", ref=device_id)
    typer.echo(f"Resumed {safe(d['name'])!r}.")


@devices_cli.command("expiry")
def devices_expiry(
    device_id: str,
    expiry: str = typer.Argument(..., help="never, 1d, 7d, 30d, or a number of seconds"),
    config_path: Path | None = ConfigOption,
) -> None:
    """Set when a device's token expires."""
    value: Any = int(expiry) if expiry.isascii() and expiry.isdigit() else expiry
    d = _call(config_path, "devices.expiry", ref=device_id, expiry=value)
    typer.echo(f"Token expires: {_ts(d['token_expires_at']) if d['token_expires_at'] else 'never'}")


@devices_cli.command("model-management")
def devices_model_management(
    device_id: str,
    allow: bool = typer.Option(..., "--allow/--deny", help="Allow or deny pull/push/delete/create/copy"),
    config_path: Path | None = ConfigOption,
) -> None:
    """Grant or revoke access to Ollama's model management endpoints."""
    d = _call(config_path, "devices.model_management", ref=device_id, allowed=allow)
    typer.echo(f"Model management for {safe(d['name'])!r}: {'allowed' if d['allow_model_management'] else 'blocked'}")


@cli.command()
def status(config_path: Path | None = ConfigOption) -> None:
    """Show the dashboard: URL, devices, streams, requests, pairing and lockdown state."""
    d = _call(config_path, "dashboard")
    pairing_state = (
        "closed" if d["pairing"] is None else f"open ({int(d['pairing']['expires_at'] - time.time())}s left)"
    )
    rows = [
        ("Public URL", d["base_url"]),
        ("TLS", d["tls_mode"]),
        ("Network mode", d["network_mode"]),
        ("Uptime", f"{int(d['uptime'] // 60)} min"),
        ("Lockdown", "ON" if d["lockdown"] else "off"),
        ("Devices", f"{d['devices_active']} active / {d['devices']} total"),
        ("Active streams", d["active_streams"]),
        ("Requests", f"{d['requests_last_minute']}/min, {d['requests_today']} today"),
        ("Pairing", pairing_state),
        ("GeoIP", d["geoip"]),
    ]
    for label, value in rows:
        typer.echo(f"{label + ':':16} {safe(value)}")


# ----- lockdown / settings -------------------------------------------------------------


@cli.command()
def lockdown(
    state: str = typer.Argument(..., help="on or off"),
    config_path: Path | None = ConfigOption,
) -> None:
    """Reject all traffic and close pairing (on), or resume (off). Devices are kept."""
    if state not in ("on", "off"):
        typer.secho("Use 'on' or 'off'", fg=typer.colors.RED, err=True)
        raise typer.Exit(2)
    result = _call(config_path, "lockdown.set", on=state == "on")
    if result["lockdown"]:
        typer.secho(f"LOCKDOWN on: {result['streams_killed']} stream(s) cut, pairing closed.", fg=typer.colors.RED)
    else:
        typer.echo("Lockdown off.")


settings_cli = typer.Typer(no_args_is_help=True, help="View or change runtime settings (until restart)")
cli.add_typer(settings_cli, name="settings")


@settings_cli.command("list")
def settings_list(config_path: Path | None = ConfigOption) -> None:
    """Show settings that can be changed while running."""
    for key, value in _call(config_path, "settings.get").items():
        typer.echo(f"{key:32} {safe(value)}")


@settings_cli.command("set")
def settings_set(key: str, value: str, config_path: Path | None = ConfigOption) -> None:
    """Change a runtime setting (lasts until restart; edit config.toml to keep it)."""
    _call(config_path, "settings.set", key=key, value=value)
    typer.echo(f"{key} = {value}")


@devices_cli.command("limits")
def devices_limits(
    device_id: str,
    config_path: Path | None = ConfigOption,
    tokens_per_day: int | None = typer.Option(None, help="0 = unlimited"),
    tokens_per_month: int | None = typer.Option(None, help="0 = unlimited"),
    requests_per_minute: int | None = typer.Option(None, help="0 = unlimited"),
    max_concurrent: int | None = typer.Option(None),
    max_num_ctx: int | None = typer.Option(None, help="0 = don't clamp"),
    max_num_predict: int | None = typer.Option(None, help="0 = don't clamp"),
    allowed_models: str | None = typer.Option(
        None, help='comma-separated names, or @hub / @split (how the pool runs a model); "" = all models'
    ),
    priority: str | None = typer.Option(None, help="low, normal or high"),
    allow_split: bool | None = typer.Option(
        None, "--allow-split/--no-allow-split", help="May use split mode (it occupies the helpers' GPUs)"
    ),
) -> None:
    """Show or change a device's limits (changes last until restart)."""
    changes = {
        k: v
        for k, v in {
            "tokens_per_day": tokens_per_day,
            "tokens_per_month": tokens_per_month,
            "requests_per_minute": requests_per_minute,
            "max_concurrent": max_concurrent,
            "max_num_ctx": max_num_ctx,
            "max_num_predict": max_num_predict,
            "allowed_models": allowed_models,
            "priority": priority,
            "allow_split": allow_split,
        }.items()
        if v is not None
    }
    d = (
        _call(config_path, "devices.limits", ref=device_id, **changes)
        if changes
        else _call(config_path, "devices.show", ref=device_id)
    )
    typer.echo(f"Limits for {safe(d['name'])}:")
    for key, value in d["limits"].items():
        shown = ", ".join(value) or "all" if isinstance(value, list) else value
        typer.echo(f"  {key:20} {safe(shown)}")
    typer.echo(f"  {'usage':20} {d['tokens_today']} tokens today, {d['tokens_month']} this month")


@devices_cli.command("ban-ip")
def devices_ban_ip(
    device_id: str,
    config_path: Path | None = ConfigOption,
    seconds: int | None = typer.Option(None, help="ban duration (default: until lifted)"),
) -> None:
    """Ban the IP a device last connected from, and suspend the device."""
    r = _call(config_path, "devices.ban_ip", ref=device_id, seconds=seconds)
    typer.echo(f"Banned {safe(r['key'])} and suspended the device; {r['streams_killed']} request(s) cut.")


bans_cli = typer.Typer(no_args_is_help=True, help="View and manage IP bans")
cli.add_typer(bans_cli, name="bans")


@bans_cli.command("list")
def bans_list(config_path: Path | None = ConfigOption) -> None:
    """List active bans."""
    bans = _call(config_path, "bans.list")
    if not bans:
        typer.echo("No active bans.")
        return
    for b in bans:
        until = "until lifted" if b["until"] is None else f"until {_ts(b['until'])}"
        kind = "manual" if b["manual"] else f"auto, strike {b['strikes']}"
        typer.echo(f"{safe(b['key']):42} {until:28} {kind:16} {safe(b['reason'])}")


@bans_cli.command("add")
def bans_add(
    ip: str,
    config_path: Path | None = ConfigOption,
    seconds: int | None = typer.Option(None, help="ban duration (default: until lifted)"),
    reason: str = typer.Option("manual", help="note for the audit log"),
) -> None:
    """Ban an IP address (IPv6: its whole /64)."""
    r = _call(config_path, "bans.add", ip=ip, seconds=seconds, reason=reason)
    typer.echo(f"Banned {safe(r['key'])}; {r['streams_killed']} request(s) cut.")


@bans_cli.command("remove")
def bans_remove(ip: str, config_path: Path | None = ConfigOption) -> None:
    """Lift a ban."""
    r = _call(config_path, "bans.remove", ip=ip)
    typer.echo("Ban lifted." if r["removed"] else "No such ban.")


service_cli = typer.Typer(no_args_is_help=True, help="Run the gate in the background (per-user service)")
cli.add_typer(service_cli, name="service")


def _run_commands(commands: list[list[str]], dry_run: bool) -> None:
    import shlex
    import subprocess

    for cmd in commands:
        cmd = [c for c in cmd if c]  # e.g. no $USER for loginctl
        typer.echo("  $ " + shlex.join(cmd))
        if not dry_run:
            try:
                result = subprocess.run(cmd, check=False)
            except OSError as exc:
                typer.secho(f"    could not run {cmd[0]}: {exc.strerror or exc}", fg=typer.colors.YELLOW)
                continue
            if result.returncode != 0:
                typer.secho(f"    (exit code {result.returncode})", fg=typer.colors.YELLOW)


@service_cli.command("install")
def service_install(
    config_path: Path | None = ConfigOption,
    dry_run: bool = typer.Option(False, "--dry-run", help="Only show what would be written and run"),
) -> None:
    """Install and start the gate as a service for the current user (headless)."""
    from . import service

    if service.running_as_admin():
        typer.secho("Refusing to install as root/Administrator: run this as your normal user.", fg=typer.colors.RED)
        raise typer.Exit(2)
    try:
        p = service.plan(config_path)
        if p.path is not None:
            typer.echo(f"{'Would write' if dry_run else 'Writing'} {p.path}")
            if dry_run:
                typer.echo(p.content)
            else:
                service.write_service_file(p)
    except (ValueError, RuntimeError, OSError) as exc:
        typer.secho(f"Cannot install the service: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None
    _run_commands(p.activate, dry_run)
    typer.echo("Note: restarting the service forgets every device (state is in memory); they must pair again.")


@service_cli.command("uninstall")
def service_uninstall(dry_run: bool = typer.Option(False, "--dry-run")) -> None:
    """Stop and remove the per-user service."""
    from . import service

    p = service.plan(None, check_paths=False)
    _run_commands(p.deactivate, dry_run)
    if p.path is not None and p.path.exists() and not dry_run:
        p.path.unlink()
        typer.echo(f"Removed {p.path}")
    if p.path is not None and p.path.suffix == ".service":
        _run_commands([["systemctl", "--user", "daemon-reload"]], dry_run)


# ----- audit / doctor ------------------------------------------------------------------


@cli.command()
def audit(
    config_path: Path | None = ConfigOption,
    limit: int = typer.Option(50, "--limit", "-n"),
    event: str | None = typer.Option(None, "--event", "-e", help="Filter by event prefix, e.g. pairing"),
) -> None:
    """Show recent audit log entries."""
    for e in _call(config_path, "audit.list", limit=limit, event=event):
        detail = " ".join(f"{safe(k)}={safe(v)}" for k, v in e["detail"].items())
        who = (e["device_id"] or "")[:8]
        typer.echo(f"{_ts(e['ts'])}  {safe(e['event']):22} {safe(e['ip'] or '-'):16} {who:8} {detail}")


@cli.command()
def doctor(config_path: Path | None = ConfigOption) -> None:
    """Check for insecure setups (Ollama exposure, file permissions, TLS)."""
    from ..common.doctor import report
    from . import doctor as doc

    config = _load(config_path)
    raise typer.Exit(report(doc.run_all(config, config_path)))


def main() -> None:
    from ..common.cli import tolerant_stdio

    tolerant_stdio()
    cli()


if __name__ == "__main__":
    main()
