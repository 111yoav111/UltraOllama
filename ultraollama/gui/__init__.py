"""The admin GUI: a web page on this machine's loopback, in the ``uo serve`` process.

It is an admin surface, so the threats are other software on this machine and other web
pages in the owner's browser, not the network:

* It listens on 127.0.0.1 only; no setting changes that.
* Every API call needs a bearer token made at startup. The owner's browser gets it in the
  link's ``#fragment``, which is never sent to a server or written to a log, and the page
  keeps it in ``sessionStorage``. Other sites can't read it, so they can't call the API.
  There is no cookie, so there is nothing for a cross-site request to ride on.
* The link is opened through an owner-only redirect file in the run directory, never
  passed on a browser's command line, where other local users could read it.
* The Host header must name this loopback address, so a DNS-rebinding page gets nothing,
  not even the page shell. A strict CSP, no CORS headers, and the page inserts every
  remote-controlled string as text, never as HTML.

API calls go to the same ``Admin.dispatch`` the CLI and the TUI use, so every check,
limit and audit entry applies unchanged.
"""

from __future__ import annotations

import contextlib
import hmac
import json
import os
import secrets
import sys
import time
import webbrowser
from collections import deque
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Iterator

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ..common.files import write_private
from ..common.ipc import AdminError

HOST = "127.0.0.1"
MAX_BODY = 64 * 1024  # admin calls are small; a big body is not one of ours
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/gui.css": ("gui.css", "text/css; charset=utf-8"),
    "/gui.js": ("gui.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/bg.svg": ("bg.svg", "image/svg+xml"),
}
LINK_FILE, OPEN_FILE = "gui.json", "gui.html"


@dataclass
class Gui:
    """The parts the page can reach (either may be missing) and what only the page needs."""

    port: int
    gate_admin: Any = None
    hub_admin: Any = None
    log_lines: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    ollama_url: str | None = None  # probed for the page when there is no hub to ask
    gate_warnings: list[str] = field(default_factory=list)  # found at startup (TLS, network, GeoIP)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.port}/#k={self.token}"

    async def call(self, part: str, cmd: str, args: dict[str, Any]) -> Any:
        if part == "gate" and self.gate_admin is not None:
            return await self.gate_admin.dispatch(cmd, args)
        if part == "hub" and self.hub_admin is not None:
            return await self.hub_admin.dispatch(cmd, args)
        if part == "gui":
            return await self._own(cmd, args)
        raise AdminError(f"{part!r} doesn't run in this process")

    async def _own(self, cmd: str, args: dict[str, Any]) -> Any:
        if cmd == "info":
            return {"gate": self.gate_admin is not None, "hub": self.hub_admin is not None}
        if cmd == "warnings":
            return self._gate_warnings()
        if cmd == "log":
            return list(self.log_lines)
        if cmd == "qr":
            text = args.get("text")
            if not isinstance(text, str) or not 0 < len(text) <= 2000:
                raise AdminError("text must be 1..2000 characters")
            return qr_svg(text)
        if cmd == "ollama" and self.ollama_url:
            return await _probe(self.ollama_url)
        if cmd == "progress" and self.hub_admin is not None:
            return progress(self.hub_admin.hub)
        raise AdminError(f"unknown command {cmd!r}")

    def _gate_warnings(self) -> list[str]:
        if self.gate_admin is None:
            return []
        from urllib.parse import urlsplit

        from ..config import is_loopback_host

        warnings = list(self.gate_warnings)
        if is_loopback_host(urlsplit(self.gate_admin.config.base_url).hostname or ""):
            warnings.append("gate.public_url is not set: pairing links point at loopback, phones can't reach them.")
        return warnings

    def write_link(self, run_dir: Path) -> Path:
        """Owner-only files for `uo gui`: the link, and a page that redirects to it. Returns the page."""
        page = run_dir / OPEN_FILE
        quoted = json.dumps(self.url)
        write_private(run_dir / LINK_FILE, json.dumps({"url": self.url, "pid": os.getpid()}).encode())
        write_private(
            page,
            (
                '<!doctype html><meta charset="utf-8"><title>UltraOllama</title>'
                f'<meta http-equiv="refresh" content="0;url={self.url}">'
                f"<script>location.replace({quoted})</script>"
                f'<p><a href="{self.url}">Open UltraOllama</a></p>'
            ).encode(),
        )
        return page

    def app(self) -> Starlette:
        assets = {
            path: (resources.files(__name__).joinpath(name).read_bytes(), ctype)
            for path, (name, ctype) in ASSETS.items()
        }
        hosts = {f"{HOST}:{self.port}", f"localhost:{self.port}"}

        def refuse(status: int, message: str) -> Response:
            return JSONResponse({"error": message}, status_code=status, headers=SECURITY_HEADERS)

        async def page(request: Request) -> Response:
            if request.headers.get("host") not in hosts:
                return refuse(421, "wrong host")
            body, ctype = assets[request.url.path]
            return Response(body, media_type=ctype, headers=SECURITY_HEADERS)

        async def api(request: Request) -> Response:
            if request.headers.get("host") not in hosts:
                return refuse(421, "wrong host")
            given = request.headers.get("authorization", "").removeprefix("Bearer ")
            if not hmac.compare_digest(given.encode(), self.token.encode()):
                return refuse(401, "open the GUI with `uo gui` (the link changes every time UltraOllama starts)")
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                return refuse(415, "JSON only")
            body = bytearray()
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_BODY:
                    return refuse(413, "too big")
            try:
                msg = json.loads(body)
                part, cmd, args = msg["part"], msg["cmd"], msg.get("args") or {}
                if not (isinstance(part, str) and isinstance(cmd, str) and isinstance(args, dict)):
                    raise TypeError
            except (ValueError, KeyError, TypeError):
                return refuse(400, "bad request")
            try:
                result = await self.call(part, cmd, args)
            except AdminError as exc:
                return refuse(400, str(exc))
            return JSONResponse({"result": result}, headers=SECURITY_HEADERS)

        routes = [Route(path, page, methods=["GET"]) for path in ASSETS]
        return Starlette(routes=[*routes, Route("/api", api, methods=["POST"])])


class GuiServer(uvicorn.Server):
    """Ctrl+C is the hub's and the gate's to catch; `uo serve` stops this server with them."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


def build_server(gui: Gui) -> tuple[GuiServer, Any]:
    """The server and its bound socket (bound now, so a busy port is reported before anything starts)."""
    from ..common.netsock import listen_socket

    config = uvicorn.Config(
        gui.app(),
        proxy_headers=False,
        server_header=False,
        date_header=False,
        access_log=False,
        log_level="warning",
        log_config=None,
        lifespan="off",
        timeout_keep_alive=30,
        limit_concurrency=64,
        h11_max_incomplete_event_size=16 * 1024,
        timeout_graceful_shutdown=1,
    )
    config.load()
    return GuiServer(config), listen_socket(HOST, gui.port)


def qr_svg(text: str) -> str:
    import io

    import qrcode
    import qrcode.image.svg

    out = io.BytesIO()
    qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2).save(out)
    return out.getvalue().decode()


def progress(hub: Any) -> dict[str, Any]:
    """What the planner and split mode are doing now: the TUI's Models-tab progress line, as data."""
    bench = hub.plans.benchmarking
    session = hub.split.session
    transfer = session.transfer() if session is not None else None
    return {
        "benchmark": None
        if not bench
        else {
            "model": bench["model"],
            "stage": bench["stage"],
            "automatic": bool(bench.get("automatic")),
            "elapsed": time.time() - bench["started"],
        },
        "split": None
        if session is None
        else {
            "model": session.model,
            "state": session.state,
            "elapsed": time.time() - session.started,
            "sent": transfer["sent"] if transfer else 0,
            "expected": transfer["expected"] if transfer else 0,
            "loading": bool(transfer and transfer["loading"]),
        },
    }


async def _probe(url: str) -> dict[str, Any]:
    import httpx

    from ..common.ollama_client import probe

    async with httpx.AsyncClient(base_url=url, trust_env=False) as client:
        try:
            o = await probe(client)
        except Exception as exc:  # noqa: BLE001 - whatever Ollama returns, the page keeps working
            return {"url": url, "reachable": False, "error": type(exc).__name__, "version": "", "models": []}
    models = [{"name": m.name, "size": m.size, "size_vram": m.size_vram} for m in o.models]
    return {"url": url, "reachable": o.reachable, "error": o.error, "version": o.version, "models": models}


def read_link(path: Path) -> str | None:
    """The running GUI's link, or None when no `uo serve` with a GUI runs (or one died without cleaning up)."""
    try:
        info = json.loads(path.read_text())
        pid, url = info["pid"], info["url"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    import psutil

    return url if isinstance(url, str) and isinstance(pid, int) and psutil.pid_exists(pid) else None


def can_open_browser() -> bool:
    """A desktop to open a browser on: never a console browser taking over an SSH terminal."""
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def open_page(page: Path) -> bool:
    return can_open_browser() and webbrowser.open(page.as_uri())
