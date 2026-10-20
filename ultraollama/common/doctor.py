"""What both doctors share: findings, the LAN probe and the report.

Each check returns ``Finding``s; ``report`` prints them as ``[OK   ]`` /
``[WARN ]`` / ``[ERROR]`` lines with a ``fix:`` below, and gives the exit code
(1 if anything is an error). Titles can carry text from the network (a
server's version string), so they are escaped before they reach the terminal.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass

import typer

from .textsafe import safe


@dataclass
class Finding:
    level: str  # ok | warn | error
    title: str
    fix: str = ""


def local_ip_addresses() -> list[str]:
    """Best-effort list of this machine's non-loopback IP addresses."""
    addrs: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            addrs.add(str(info[4][0]))
    except OSError:
        pass
    # The UDP "connect" trick reveals the primary outbound address; no packet is sent.
    for family, target in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect((target, 9))
                addrs.add(s.getsockname()[0])
        except OSError:
            pass
    result = []
    for a in addrs:
        try:
            ip = ipaddress.ip_address(a.split("%")[0])
        except ValueError:
            continue
        if not ip.is_loopback and not ip.is_unspecified and not ip.is_link_local:
            result.append(str(ip))
    return sorted(result)


def reachable_on(addresses: list[str], port: int, timeout: float = 0.5) -> list[str]:
    """Which of ``addresses`` accept connections on ``port``."""
    exposed = []
    for addr in addresses:
        try:
            with socket.create_connection((addr, port), timeout=timeout):
                exposed.append(addr)
        except OSError:
            continue
    return exposed


COLORS = {"ok": typer.colors.GREEN, "warn": typer.colors.YELLOW, "error": typer.colors.RED}


def reachable_on_lan(port: int, timeout: float = 0.5) -> list[str]:
    """The non-loopback addresses on which something accepts connections on ``port``."""
    return reachable_on(local_ip_addresses(), port, timeout)


def report(findings: list[Finding]) -> int:
    """Print the findings; returns the exit code (1 if any is an error)."""
    worst = "ok"
    for f in findings:
        typer.secho(f"[{f.level.upper():5}] {safe(f.title)}", fg=COLORS[f.level])
        for i, line in enumerate(f.fix.splitlines()):
            typer.echo(f"        {'fix: ' if i == 0 else '     '}{line}")
        if f.level == "error" or (f.level == "warn" and worst == "ok"):
            worst = f.level
    return 1 if worst == "error" else 0
