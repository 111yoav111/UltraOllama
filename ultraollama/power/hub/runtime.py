"""The running hub's live state and its one snapshot.

Everything that shows the hub's state - ``GET /ollamapower/status``, the CLI
over the admin channel, the TUI from Phase 2 and later OllamaGate - reads the
same ``Hub.get_snapshot()`` dict (DCP's pattern). All of it runs on one event
loop, so plain method calls are atomic with respect to each other.

Nothing here is persisted; ``state.json`` (via ``StateStore``) is for nodes,
benchmarks and plans only.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx

from ...common.bans import BanList
from ...common.modelname import canonical
from ...common.ollama_client import OllamaStatus, human_bytes, probe
from ...common.proxy import GenerationStats
from .. import __version__
from ..config import Config, is_loopback_host
from ..eventlog import EventLog, NullEventLog
from ..scheduling.request_queue import RequestGate
from ..scheduling.task_pool import TaskPriority
from ..state import StateStore
from .control_server import ControlServer
from .engines.split import SplitEngine
from .ledger import LendingLedger
from .nodes import NodeRegistry
from .plans import PlanBook

log = logging.getLogger("ollamapower.hub")

OLLAMA_POLL_INTERVAL = 5.0
RECENT_WINDOW = 60.0  # seconds counted in "requests last minute"
MAX_RECENT = 10_000
MAX_EVENTS = 500
LOCAL_POLL_INTERVAL = 2.0
ENGINE_LOCAL = "local-ollama"

_stream_ids = itertools.count(1)


def model_key(name: str) -> str:
    """Ollama's canonical name (``common/modelname.py``): ``LLAMA3``, ``library/llama3`` == ``llama3:latest``."""
    return canonical(name)


@dataclass
class ActiveStream:
    """One request being served (or waiting for a slot)."""

    method: str
    path: str
    priority: TaskPriority
    model: str = ""
    # The paired device it came through the gate for (its id), "" for a local client.
    device: str = ""
    engine: str = ENGINE_LOCAL
    helpers: tuple[str, ...] = ()  # node ids of the helpers of a split-mode answer (lend and borrow)
    id: int = field(default_factory=lambda: next(_stream_ids))
    started: float = field(default_factory=time.monotonic)
    queued_ms: int | None = None  # None while still waiting for a slot
    bytes_out: int = 0
    killed: asyncio.Event = field(default_factory=asyncio.Event)
    kill_reason: str = ""

    def kill(self, reason: str) -> None:
        self.kill_reason = reason
        self.killed.set()


class Hub:
    def __init__(self, config: Config, state: StateStore | None = None, events: EventLog | None = None) -> None:
        self.config = config
        self.state = state
        self.events = events or NullEventLog()
        self.gate = RequestGate(config.hub.max_concurrency, config.hub.max_queue)
        self.started_at = time.time()
        self.streams: dict[int, ActiveStream] = {}
        self.ollama = OllamaStatus(reachable=False, error="not checked yet")
        self.last_generation: dict[str, GenerationStats] = {}
        self.requests_total = 0
        self.requests_failed = 0
        self._recent: deque[float] = deque(maxlen=MAX_RECENT)
        self.extra_warnings: list[str] = []
        # The recent event feed (also written to events.jsonl) for the TUI's log screen.
        self.recent_events: deque[dict[str, Any]] = deque(maxlen=MAX_EVENTS)
        self.event_seq = 0
        # Called with (kind, fields) for every event, e.g. the gate's audit log under `ultraollama serve`.
        self.event_listeners: list[Any] = []
        self.ledger = LendingLedger()
        self.registry = NodeRegistry(state, self.event, config.control.heartbeat_timeout)
        self.control: ControlServer | None = None
        # One ban list for the control plane and, in one process with the hub, the gate.
        b = config.bans
        self.bans = BanList(b.failures, b.window_seconds, b.ban_seconds, b.max_ban_seconds)
        self.fingerprint = ""
        # gate.network.TailscaleInfo when control.remote_helpers = "tailscale" (checked at start).
        self.tailnet: Any = None
        self.local_static: dict[str, Any] = {}
        self.local_sample: dict[str, Any] = {}
        self.split = SplitEngine(self)
        self.plans = PlanBook(self)
        # Lets the benchmark's own requests choose an engine (X-OllamaPower-Bench); unguessable, per run.
        self.bench_secret = secrets.token_hex(16)

    # ----- events ----------------------------------------------------------------------

    def event(self, kind: str, **fields: Any) -> None:
        """Record an event: the rotating events.jsonl and the in-memory feed."""
        self.events.event(kind, **fields)
        self.event_seq += 1
        self.recent_events.append({"seq": self.event_seq, "ts": time.time(), "kind": kind, **fields})
        for listener in list(self.event_listeners):
            try:
                listener(kind, fields)
            except Exception:  # noqa: BLE001 - a listener must never break the hub
                log.exception("event listener failed")

    # ----- control plane -----------------------------------------------------------------

    async def start_control(self, key: Any, token: str | None, sock: Any = None) -> ControlServer:
        from ..core.encrypt_layer import public_key_fingerprint

        self.fingerprint = public_key_fingerprint(key.public_key())
        self.control = ControlServer(self.config.control, self.registry, key, token, self.event, self.bans)
        self.control.on_rpc = self.split.on_rpc
        self.control.on_node_state = self.split.on_node_state
        await self.control.start(sock)
        self.event("control_start", port=self.control.port, fingerprint=self.fingerprint)
        return self.control

    async def set_lockdown(self, on: bool) -> None:
        """Lockdown pauses lending: no helper is used and a running split model gives its GPUs back."""
        self.registry.set_lockdown(on)
        if on:
            await self.split.stop(reason="lockdown")

    async def stop_control(self) -> None:
        if self.control is not None:
            await self.control.close()

    async def poll_local(self) -> None:
        """The hub's own CPU/GPU, for the Overview screen."""
        from ..telemetry import Telemetry

        probe = await asyncio.to_thread(Telemetry)
        self.local_static = await asyncio.to_thread(probe.static)
        while True:
            try:
                self.local_sample = await asyncio.to_thread(probe.sample)
            except Exception as exc:  # noqa: BLE001 - telemetry is best effort
                log.debug("local telemetry failed: %s", type(exc).__name__)
            await asyncio.sleep(LOCAL_POLL_INTERVAL)

    # ----- streams ---------------------------------------------------------------------

    def register_stream(self, method: str, path: str, priority: TaskPriority, device: str = "") -> ActiveStream:
        stream = ActiveStream(method=method, path=path, priority=priority, device=device)
        self.streams[stream.id] = stream
        return stream

    def finish_stream(self, stream: ActiveStream, status: int, outcome: str) -> None:
        """Forget the stream, count it and write its metadata line (never content)."""
        if self.streams.pop(stream.id, None) is None:
            return
        self.requests_total += 1
        self._recent.append(time.monotonic())
        if status >= 500 or outcome not in ("complete", "client_disconnect"):
            self.requests_failed += 1
        self.events.request(
            method=stream.method,
            path=stream.path,
            model=stream.model,
            priority=stream.priority.name.lower(),
            device=stream.device,
            engine=stream.engine,
            status=status,
            outcome=outcome,
            queue_ms=stream.queued_ms,
            duration_ms=int((time.monotonic() - stream.started) * 1000),
            bytes_out=stream.bytes_out,
        )

    def kill_all_streams(self, reason: str) -> int:
        streams = list(self.streams.values())
        for stream in streams:
            stream.kill(reason)
        return len(streams)

    def record_generation(self, model: str, stats: GenerationStats, stream: ActiveStream | None = None) -> None:
        if model:
            self.last_generation[model_key(model)] = stats
        if stream is not None and stream.helpers:
            self.ledger.credit(stream.helpers, stream.device, stats.prompt_tokens + stats.gen_tokens)

    # ----- Ollama ----------------------------------------------------------------------

    async def poll_ollama(self, client: httpx.AsyncClient) -> None:
        """Keep ``self.ollama`` fresh; logs when Ollama goes away or comes back."""
        while True:
            try:
                status = await probe(client)
            except Exception as exc:  # noqa: BLE001 - whatever Ollama returns, keep polling
                status = OllamaStatus(reachable=False, error=type(exc).__name__)
            if status.reachable != self.ollama.reachable and self.ollama.error != "not checked yet":
                kind = "ollama_up" if status.reachable else "ollama_down"
                self.events.event(kind, url=self.config.ollama.url, error=status.error)
                (log.info if status.reachable else log.warning)(
                    "Ollama %s at %s", "is back" if status.reachable else "unreachable", self.config.ollama.url
                )
            self.ollama = status
            await asyncio.sleep(OLLAMA_POLL_INTERVAL)

    # ----- snapshot --------------------------------------------------------------------

    def join_addresses(self) -> list[str]:
        """What helpers pass to ``--hub``: this PC's LAN addresses (with the port if it isn't the default)."""
        return join_addresses(self.config.control.host, self.config.control.port) if self.control is not None else []

    def warnings(self) -> list[str]:
        warnings = list(self.extra_warnings)
        warnings.extend(self.split.warnings())
        warnings.extend(self.plans.warnings())
        if self.state is not None:
            warnings.extend(self.state.warnings)
        if not is_loopback_host(self.config.hub.host):
            warnings.append(
                f"The front door listens on {self.config.hub.host}, not loopback: "
                "anyone on that network can use Ollama."
            )
        if not self.ollama.reachable and self.ollama.error != "not checked yet":
            warnings.append(
                f"Ollama is not reachable at {self.config.ollama.url} ({self.ollama.error}); "
                "run `ultraollama power doctor`."
            )
        for node in self.registry.nodes.values():
            warnings.extend(node.warnings())
        for m in self.ollama.models:
            if m.spilled and self.plans.route(m.name) is None and self.plans.record(m.name)["pin"] != "local":
                hint = (
                    "it will be benchmarked with helpers while the hub is idle"
                    if self.config.planner.auto_benchmark
                    and not self.plans.stopped_text(m.name, self.plans.record(m.name))
                    else f"`ultraollama power models benchmark {m.name}` checks whether helpers make it faster"
                )
                warnings.append(
                    f"{m.name} is only {m.vram_percent}% in VRAM "
                    f"({human_bytes(m.size_vram)} of {human_bytes(m.size)}): the rest runs on the CPU; {hint}."
                )
        return warnings

    def get_snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        while self._recent and now - self._recent[0] > RECENT_WINDOW:
            self._recent.popleft()
        o = self.ollama
        return {
            "version": __version__,
            "uptime_s": round(time.time() - self.started_at, 1),
            "frontdoor": {"url": self.config.frontdoor_url},
            "ollama": {
                "url": self.config.ollama.url,
                "reachable": o.reachable,
                "version": o.version,
                "error": o.error,
                "models": [
                    {
                        "name": m.name,
                        "size": m.size,
                        "size_vram": m.size_vram,
                        "vram_percent": m.vram_percent,
                        "spilled": m.spilled,
                        "engine": ENGINE_LOCAL,
                        "last_gen_tps": round(self.last_generation[model_key(m.name)].gen_tps, 1)
                        if model_key(m.name) in self.last_generation
                        else None,
                    }
                    for m in o.models
                ]
                + [
                    {
                        "name": e["name"],
                        "size": e["size"],
                        "size_vram": e["size_vram"],
                        "vram_percent": 100 if not e["size"] else min(100, e["size_vram"] * 100 // e["size"]),
                        "spilled": False,
                        "engine": "split",
                        "nodes": e["ollamapower"]["nodes"],
                        "last_gen_tps": round(self.last_generation[model_key(e["name"])].gen_tps, 1)
                        if model_key(e["name"]) in self.last_generation
                        else None,
                    }
                    for e in self.split.ps_entries()
                ],
            },
            "split": self.split.snapshot(),
            "plans": self.plans.snapshot(),
            "queue": {
                "capacity": self.gate.capacity,
                "active": self.gate.active,
                "waiting": self.gate.waiting,
                "waiting_by_priority": self.gate.waiting_by_priority(),
                "max_queue": self.gate.max_queue,
            },
            "streams": [
                {
                    "id": s.id,
                    "method": s.method,
                    "path": s.path,
                    "model": s.model,
                    "priority": s.priority.name.lower(),
                    "engine": s.engine,
                    "state": "queued" if s.queued_ms is None else "running",
                    "age_s": round(now - s.started, 1),
                    "bytes_out": s.bytes_out,
                }
                for s in self.streams.values()
            ],
            "requests": {
                "total": self.requests_total,
                "failed": self.requests_failed,
                "last_minute": len(self._recent),
            },
            "generation": {
                model: {
                    "gen_tps": round(g.gen_tps, 1),
                    "prompt_tps": round(g.prompt_tps, 1),
                    "gen_tokens": g.gen_tokens,
                    "prompt_tokens": g.prompt_tokens,
                    "at": g.at,
                }
                for model, g in self.last_generation.items()
            },
            "nodes": self.registry.snapshot(),
            "control": {
                "enabled": self.control is not None,
                # control.enabled in config.toml: off by choice, vs. on but not running (no usable token)
                "configured": self.config.control.enabled,
                "port": self.control.port if self.control is not None and self.control.server else None,
                "fingerprint": self.fingerprint,
                "join": self.join_addresses(),
                "bans": {ip: None if left is None else round(left) for ip, left in self.bans.active().items()},
            },
            "hub_hardware": {**self.local_static, "live": self.local_sample},
            "events": list(self.recent_events)[-20:],
            "warnings": self.warnings(),
        }


def join_addresses(host: str, port: int) -> list[str]:
    """This PC's private LAN addresses as a helper types them after ``--hub`` ([] when helpers can't reach it)."""
    from ..agent.config import DEFAULT_HUB_PORT
    from ..setup import lan_addresses

    if is_loopback_host(host):
        return []
    try:
        ips = lan_addresses()
    except Exception:  # noqa: BLE001 - a hint, never a reason for status to fail
        return []
    return [ip if port == DEFAULT_HUB_PORT else f"{ip}:{port}" for ip in ips]
