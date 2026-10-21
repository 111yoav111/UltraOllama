"""One ``config.toml`` for the whole of UltraOllama, plus ``ULTRAOLLAMA_<SECTION>__<KEY>`` env overrides.

Everything has a safe default, so running without a config file works. The
sections, by part:

* ``[ollama]``: the real Ollama (moved off 11434 so the hub can take it).
* ``[hub]``, ``[control]``, ``[llamacpp]``, ``[split]``, ``[planner]``: the
  hub's loopback front door, the helpers' control plane and split mode.
* ``[gate]``, ``[network]``, ``[tls]``, ``[pairing]``, ``[limits]``,
  ``[notify]``, ``[geoip]``: the internet-facing door and its devices.
* ``[bans]``: one ban policy for the gate and the control plane.
* ``[logging]``: both programs' logging keys.

Files and environments from before the merge still load, with a note telling
the owner what changed (``Config.notes``) and that ``ultraollama config
migrate`` writes the new file:

* OllamaGate's ``[server]`` is ``[gate]``; its ``[ollama] url`` (where the
  gate forwarded to) is ``gate.upstream``, and its timeouts are ``[ollama]``'s.
* OllamaPower's ``control.ban_*`` keys are ``[bans]``.
* ``OLLAMAGATE_*`` and ``OLLAMAPOWER_*`` env vars map the same way; a new
  ``ULTRAOLLAMA_*`` variable wins over an old one.
* The config dir is ``.../ultraollama``. Until it exists, each program keeps
  using its old dir (``.../ollamagate`` or ``.../ollamapower``) if there is one,
  so certificates, keys and state stay where they are.

The shared cluster token is a secret and never lives here (see
``power/files.py``).
"""

from __future__ import annotations

import ipaddress
import math
import os
import sys
import tomllib
import typing
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from pathlib import Path
from urllib.parse import urlsplit

ENV_PREFIX = "ULTRAOLLAMA_"
LEGACY_ENV_PREFIX = {"gate": "OLLAMAGATE_", "power": "OLLAMAPOWER_"}
DIR_NAME = "ultraollama"
LEGACY_DIR_NAME = {"gate": "ollamagate", "power": "ollamapower"}
# Env vars with a config prefix that are not config overrides.
NON_CONFIG_ENV = {
    f"{prefix}{name}" for prefix in (ENV_PREFIX, *LEGACY_ENV_PREFIX.values()) for name in ("TOKEN", "CONFIG_DIR")
}
MIGRATE_HINT = "run `ultraollama config migrate` to write the new config.toml"


class ConfigError(ValueError):
    """Raised when the configuration is invalid or insecure."""


def _config_home() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def default_config_dir() -> Path:
    return _config_home() / DIR_NAME


def legacy_config_dir(program: str) -> Path:
    """Where OllamaGate (``program="gate"``) or OllamaPower (``"power"``) kept its files."""
    return _config_home() / LEGACY_DIR_NAME[program]


def resolve_config_dir(program: str, env: Mapping[str, str] | None = None) -> tuple[Path, list[str]]:
    """The config dir ``program`` uses, and notes about old names still in use.

    ``ULTRAOLLAMA_CONFIG_DIR`` wins, then the program's old variable, then the
    new default dir if it exists, then the program's old default dir if that
    exists (so nothing has to move before the owner migrates), else the new one.
    """
    env = os.environ if env is None else env
    if env.get(ENV_PREFIX + "CONFIG_DIR"):
        return Path(env[ENV_PREFIX + "CONFIG_DIR"]), []
    old_var = LEGACY_ENV_PREFIX[program] + "CONFIG_DIR"
    if env.get(old_var):
        return Path(env[old_var]), [f"{old_var} is the old name of {ENV_PREFIX}CONFIG_DIR"]
    new, old = default_config_dir(), legacy_config_dir(program)
    if not new.exists() and old.is_dir():
        return old, [f"using the old config dir {old}; {MIGRATE_HINT}"]
    return new, []


# ----- sections ------------------------------------------------------------------------


@dataclass
class OllamaConfig:
    # Where the real Ollama listens (after the hub's port move; see `ultraollama power doctor`).
    url: str = "http://127.0.0.1:11435"
    connect_timeout: float = 5.0
    # Max seconds to wait for Ollama's next bytes; 0 = no limit (the default, like
    # Ollama itself: a big pull or a long "stream": false answer sends nothing for
    # minutes). A client that hangs up still stops the request at once.
    read_timeout: float = 0.0


@dataclass
class HubConfig:
    # The front door. Clients that used Ollama's default port keep working unchanged.
    host: str = "127.0.0.1"
    port: int = 11434
    # Inference requests forwarded at once; the rest wait in the priority queue.
    # Match it to Ollama's OLLAMA_NUM_PARALLEL: higher lets Ollama queue requests
    # itself (first come first served, priorities lost), lower leaves Ollama idle.
    max_concurrency: int = 4
    # Waiting requests beyond this get 503 at once instead of queueing.
    max_queue: int = 256
    # Seconds a request may wait for a slot before getting 503 "busy".
    queue_timeout: float = 300.0
    # Inference request bodies are read whole (to see the model); images make them big.
    max_body_bytes: int = 100 * 1024 * 1024
    max_connections: int = 512


DEFAULT_AGENT_NETWORKS = [
    "127.0.0.0/8",
    "::1/128",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",  # CGNAT, incl. Tailscale
    "fc00::/7",
    "fe80::/10",
]


@dataclass
class ControlConfig:
    """The control plane helpers connect to (DCP's protocol, encrypted). Its bans are ``[bans]``."""

    enabled: bool = True
    # Helpers on the LAN must reach it, so it listens on all interfaces by default;
    # connections from outside allowed_networks are dropped before the handshake.
    host: str = "0.0.0.0"
    port: int = 9000
    allowed_networks: list[str] = field(default_factory=lambda: list(DEFAULT_AGENT_NETWORKS))
    # An agent silent for this long is treated as gone (it beats every 2 s).
    heartbeat_timeout: float = 10.0
    # Everything before the token is checked (RSA exchange + hello) must finish in this many seconds.
    handshake_timeout: float = 10.0
    max_nodes: int = 32
    # Unfinished handshakes one IP may hold open at once (a helper needs one).
    max_pending_per_ip: int = 4
    # Helpers may log in with the shared cluster token from .env. Helpers paired with a code or link
    # have their own token; once every helper is paired, false refuses the shared one.
    allow_cluster_token: bool = True
    # Experimental: "tailscale" lets helpers outside the LAN join over Tailscale (paired only,
    # used only when the LAN can't hold a model). "off" = as before. See power/hub/remote.py.
    remote_helpers: str = "off"


@dataclass
class LlamaCppConfig:
    # auto | cpu | metal | vulkan | cuda12 | cuda13 | rocm. auto = Metal on Apple
    # Silicon, Vulkan with a GPU, CPU otherwise. CUDA is faster on NVIDIA but a
    # 580-770 MB download.
    backend: str = "auto"
    # Use your own build instead of downloading (it must be the pinned build).
    path: str = ""


@dataclass
class SplitConfig:
    """Split mode: one model across the hub's GPU and helpers' GPUs (llama.cpp RPC)."""

    # Seconds an idle split model stays loaded before the GPU goes back to Ollama.
    keep_alive: float = 300.0
    # Context size when the plan doesn't set one.
    default_ctx: int = 4096
    # Seconds to wait for llama-server to load the model (first loads copy the
    # weights to the helpers over the network: 13 GB over Wi-Fi took 16 minutes).
    load_timeout: float = 3600.0
    # No token for this long counts as a failure.
    stall_timeout: float = 120.0


@dataclass
class PlannerConfig:
    """When the hub uses split mode by itself (Golden rule: never slower than plain Ollama)."""

    # Split mode is chosen only if its generation speed beats plain Ollama by this much (0.10 = 10 %).
    min_gain: float = 0.10
    # Added to weights + KV cache when estimating whether a model fits the hub's VRAM.
    memory_margin: float = 0.10
    # Benchmark models that would benefit, by itself, while the hub is idle. A benchmark
    # unloads Ollama's models and is abandoned as soon as a request arrives.
    auto_benchmark: bool = True
    # Seconds without any request before an automatic benchmark may start.
    idle_seconds: float = 300.0
    # After a split failure, Ollama serves the model for at least this long, then split
    # mode is tried again once all of the plan's helpers are back. The pause doubles with
    # every failure in a row (up to an hour) and starts over once split mode answers again.
    # Failures that can't go away by themselves (llama.cpp can't load the model, llama.cpp
    # missing or the wrong build) wait for the model, its context or llama.cpp to change.
    retry_after: float = 120.0
    # The benchmark workload (same for every engine): prompt size and tokens generated.
    prompt_tokens: int = 512
    gen_tokens: int = 128


@dataclass
class GateConfig:
    """The internet-facing door (OllamaGate's ``[server]``)."""

    # Whether `ultraollama serve` starts the gate next to the hub. Off by default: no new listener
    # unless the owner asks for one. (`ultraollama gate serve` always runs it.)
    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 8443
    # Public base URL used in pairing links/QR codes, e.g. "https://my-pc.tailnet.ts.net:8443".
    # Empty = derived from host/port.
    public_url: str = ""
    # Where authenticated requests go. Empty = the hub's front door (hub.host:hub.port),
    # which is also where Ollama itself listens when no hub runs. Must be loopback.
    upstream: str = ""
    max_body_bytes: int = 20 * 1024 * 1024
    # Seconds a client gets to send request headers / the whole request body.
    header_timeout: float = 15.0
    body_timeout: float = 120.0
    # Connection caps (slowloris / resource exhaustion protection).
    max_connections: int = 512
    max_connections_per_ip: int = 32
    # Requests forwarded upstream at once (all devices); the rest queue by priority.
    max_upstream_concurrency: int = 4
    # Seconds a request may wait in that queue before getting 503 "server busy".
    queue_timeout: float = 120.0


@dataclass
class NetworkConfig:
    # direct | tailscale | cloudflare | letsencrypt
    mode: str = "direct"
    # Peers allowed to set X-Forwarded-For / CF-Connecting-IP (CIDRs). Empty = trust nobody.
    trusted_proxies: list[str] = field(default_factory=list)


@dataclass
class TLSConfig:
    # self-signed | files | off   ("off" is only allowed on loopback)
    mode: str = "self-signed"
    cert_file: str = ""
    key_file: str = ""
    # Extra DNS names / IPs for the self-signed certificate.
    extra_sans: list[str] = field(default_factory=list)
    # mTLS: issue each device a client certificate at pairing and require it
    # (together with the token) on every request.
    client_certs: bool = False


@dataclass
class PairingConfig:
    ttl_seconds: int = 300
    max_attempts: int = 5
    requests_per_minute_per_ip: int = 10


@dataclass
class LimitsConfig:
    """Default per-device limits. 0 means unlimited where it makes sense."""

    tokens_per_day: int = 0
    tokens_per_month: int = 0
    requests_per_minute: int = 60
    max_concurrent: int = 2
    max_num_ctx: int = 8192
    max_num_predict: int = 4096
    # Model names, or classes: "@hub" (models the hub runs on its own) and "@split" (models the
    # pool runs across helpers). Empty = all models.
    allowed_models: list[str] = field(default_factory=list)
    allow_model_management: bool = False
    priority: str = "normal"  # low | normal | high
    # Split mode occupies the helpers' GPUs: only devices the owner trusts with it may use it.
    allow_split: bool = False
    # Lend and borrow: a device whose PC also lends compute (`ultraollama devices link`) gets this
    # share of the tokens its helper generated for others today on top of its daily quota
    # (tokens_per_day; nothing changes without one). 0 = off; lend_bonus_max caps it (0 = no cap).
    lend_bonus: float = 0.0
    lend_bonus_max: int = 0


@dataclass
class BansConfig:
    """Failed logins, pairing attempts and helper handshakes: N within window_seconds -> ban, doubling per repeat.

    The defaults take the stricter of the two old ones: OllamaPower's 5 failures,
    OllamaGate's one-hour ban and one-week cap.
    """

    failures: int = 5
    window_seconds: int = 600
    ban_seconds: int = 3600
    max_ban_seconds: int = 7 * 86400


# Classes a device's allowed_models may name instead of a model.
MODEL_CLASSES = ("@hub", "@split")
NOTIFY_EVENTS = ("pairing", "new_ip", "ban", "lockdown")


@dataclass
class NotifyConfig:
    """Owner notifications (all off by default). See gate/notify.py."""

    ntfy_url: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    desktop: bool = False
    events: list[str] = field(default_factory=lambda: list(NOTIFY_EVENTS))


@dataclass
class GeoIPConfig:
    """Offline GeoIP (see gate/geoip.py). Off unless a database is set."""

    database: str = ""  # path to a country .mmdb (DB-IP Country Lite / GeoLite2-Country)
    allow_countries: list[str] = field(default_factory=list)  # ISO codes; empty = all
    deny_countries: list[str] = field(default_factory=list)


@dataclass
class LoggingConfig:
    level: str = "info"  # debug | info | warning | error
    # Rotating JSON-lines files in <config dir>/logs: size of each file, files kept.
    file_max_bytes: int = 10 * 1024 * 1024
    file_backups: int = 5
    # The gate's in-memory logs: entries kept.
    audit_size: int = 5000
    request_log_size: int = 5000
    # Prompt/response content is never logged unless this is explicitly enabled.
    log_content: bool = False


@dataclass
class GuiConfig:
    """The admin GUI in the browser (see gui/__init__.py). Always on 127.0.0.1, never reachable from the network."""

    enabled: bool = True
    port: int = 11433
    # `uo serve` opens it in the browser when this PC has a desktop (never over SSH).
    open_browser: bool = True


SECTIONS = (
    "ollama",
    "hub",
    "control",
    "llamacpp",
    "split",
    "planner",
    "gate",
    "network",
    "tls",
    "pairing",
    "limits",
    "bans",
    "notify",
    "geoip",
    "logging",
    "gui",
)


@dataclass
class Config:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    hub: HubConfig = field(default_factory=HubConfig)
    control: ControlConfig = field(default_factory=ControlConfig)
    llamacpp: LlamaCppConfig = field(default_factory=LlamaCppConfig)
    split: SplitConfig = field(default_factory=SplitConfig)
    planner: PlannerConfig = field(default_factory=PlannerConfig)
    gate: GateConfig = field(default_factory=GateConfig)
    network: NetworkConfig = field(default_factory=NetworkConfig)
    tls: TLSConfig = field(default_factory=TLSConfig)
    pairing: PairingConfig = field(default_factory=PairingConfig)
    limits: LimitsConfig = field(default_factory=LimitsConfig)
    bans: BansConfig = field(default_factory=BansConfig)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    geoip: GeoIPConfig = field(default_factory=GeoIPConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    gui: GuiConfig = field(default_factory=GuiConfig)
    config_dir: Path = field(default_factory=default_config_dir)
    # What the loader had to translate from before the merge, for the CLI to show.
    notes: list[str] = field(default_factory=list, compare=False, repr=False)

    def validate(self) -> None:
        self._validate_hub()
        self._validate_gate()
        b = self.bans
        if b.failures < 1 or b.window_seconds < 1 or b.ban_seconds < 1 or b.max_ban_seconds < b.ban_seconds:
            raise ConfigError("bans: failures, window_seconds and ban_seconds must be positive; max >= ban_seconds")
        if not (1 <= self.gui.port <= 65535):
            raise ConfigError(f"gui.port out of range: {self.gui.port}")
        lg = self.logging
        lg.level = lg.level.lower()
        if lg.level not in ("debug", "info", "warning", "error"):
            raise ConfigError("logging.level must be debug, info, warning or error")
        if lg.file_max_bytes < 64 * 1024 or lg.file_backups < 1:
            raise ConfigError("logging.file_max_bytes must be at least 65536 and logging.file_backups at least 1")
        if lg.audit_size < 0 or lg.request_log_size < 0:
            raise ConfigError("logging.audit_size and logging.request_log_size must not be negative")

    def _validate_hub(self) -> None:
        h = self.hub
        if not (1 <= h.port <= 65535):
            raise ConfigError(f"hub.port out of range: {h.port}")
        for name in ("max_concurrency", "max_queue", "max_body_bytes", "max_connections"):
            if getattr(h, name) <= 0:
                raise ConfigError(f"hub.{name} must be positive")
        for name, value in (
            ("hub.queue_timeout", h.queue_timeout),
            ("ollama.connect_timeout", self.ollama.connect_timeout),
        ):
            if not math.isfinite(value) or value <= 0:
                raise ConfigError(f"{name} must be a positive number")
        if not math.isfinite(self.ollama.read_timeout) or self.ollama.read_timeout < 0:
            raise ConfigError("ollama.read_timeout must be 0 (no limit) or a positive number")
        up_port = _loopback_url_port("ollama.url", self.ollama.url, "Ollama must stay local")
        if up_port is None:
            # Ollama's own default is 11434 but a URL's is 80/443; an explicit port leaves no doubt.
            raise ConfigError(
                f"ollama.url needs an explicit port, e.g. http://{urlsplit(self.ollama.url).netloc}:11435"
            )
        serves_loopback = is_loopback_host(h.host) or h.host in ("0.0.0.0", "::", "")
        if serves_loopback and up_port == h.port:
            raise ConfigError(
                f"ollama.url uses port {h.port}, which is the front door's own port; move Ollama "
                "to another port (default 11435, see `ultraollama power doctor`)"
            )
        c = self.control
        if not (1 <= c.port <= 65535):
            raise ConfigError(f"control.port out of range: {c.port}")
        if c.enabled and c.port == h.port:
            raise ConfigError("control.port must differ from hub.port")
        for name in ("heartbeat_timeout", "handshake_timeout"):
            value = getattr(c, name)
            if not math.isfinite(value) or value <= 0:
                raise ConfigError(f"control.{name} must be a positive number")
        if c.max_nodes < 1 or c.max_pending_per_ip < 1:
            raise ConfigError("control.max_nodes and control.max_pending_per_ip must be positive")
        if c.enabled and not c.allowed_networks:
            raise ConfigError(
                "control.allowed_networks is empty, so no helper could connect: list your LAN ranges "
                "(see config.example.toml) or set control.enabled = false"
            )
        networks = []
        for cidr in c.allowed_networks:
            try:
                networks.append(ipaddress.ip_network(cidr, strict=False))
            except ValueError:
                raise ConfigError(f"invalid control.allowed_networks entry {cidr!r}") from None
        from .power.hub.remote import REMOTE_MODES, TAILNET

        if c.remote_helpers not in REMOTE_MODES:
            raise ConfigError(f"control.remote_helpers must be one of {', '.join(REMOTE_MODES)}")
        if c.remote_helpers == "tailscale" and not all(
            any(t.version == n.version and t.subnet_of(n) for n in networks) for t in TAILNET
        ):
            raise ConfigError(
                "control.remote_helpers = 'tailscale' needs Tailscale's ranges (100.64.0.0/10 and "
                "fd7a:115c:a1e0::/48, or fc00::/7) in control.allowed_networks"
            )
        from .power.llamacpp.variants import BACKENDS

        if self.llamacpp.backend not in BACKENDS:
            raise ConfigError(f"llamacpp.backend must be one of {', '.join(BACKENDS)}")
        sp = self.split
        for name in ("keep_alive", "load_timeout", "stall_timeout"):
            value = getattr(sp, name)
            if not math.isfinite(value) or value <= 0:
                raise ConfigError(f"split.{name} must be a positive number")
        if not 256 <= sp.default_ctx <= 1_048_576:
            raise ConfigError("split.default_ctx must be between 256 and 1048576")
        pl = self.planner
        if not (math.isfinite(pl.min_gain) and 0 <= pl.min_gain <= 10):
            raise ConfigError("planner.min_gain must be between 0 and 10 (0.10 = 10 %)")
        if not (math.isfinite(pl.memory_margin) and 0 <= pl.memory_margin <= 2):
            raise ConfigError("planner.memory_margin must be between 0 and 2")
        for name in ("idle_seconds", "retry_after"):
            value = getattr(pl, name)
            if not math.isfinite(value) or value <= 0:
                raise ConfigError(f"planner.{name} must be a positive number")
        if not 16 <= pl.prompt_tokens <= 32768 or not 8 <= pl.gen_tokens <= 4096:
            raise ConfigError("planner.prompt_tokens must be 16-32768 and planner.gen_tokens 8-4096")

    def _validate_gate(self) -> None:
        s = self.gate
        if not (1 <= s.port <= 65535):
            raise ConfigError(f"gate.port out of range: {s.port}")
        for name in ("max_body_bytes", "max_connections", "max_connections_per_ip", "max_upstream_concurrency"):
            if getattr(s, name) <= 0:
                raise ConfigError(f"gate.{name} must be positive")
        for name, value in (
            ("gate.header_timeout", s.header_timeout),
            ("gate.body_timeout", s.body_timeout),
            ("gate.queue_timeout", s.queue_timeout),
        ):
            if not math.isfinite(value) or value <= 0:
                raise ConfigError(f"{name} must be a positive number")
        if s.upstream:
            _loopback_url_port("gate.upstream", s.upstream, "the gate only forwards to this machine")
        lim = self.limits
        for name in ("tokens_per_day", "tokens_per_month", "requests_per_minute", "max_num_ctx", "max_num_predict"):
            if getattr(lim, name) < 0:
                raise ConfigError(f"limits.{name} must not be negative")
        if lim.max_concurrent < 1:
            raise ConfigError("limits.max_concurrent must be at least 1")
        if not math.isfinite(lim.lend_bonus) or not 0 <= lim.lend_bonus <= 100:
            raise ConfigError("limits.lend_bonus must be between 0 and 100 (a share of the tokens lent)")
        if lim.lend_bonus_max < 0:
            raise ConfigError("limits.lend_bonus_max must not be negative")
        if lim.priority not in ("low", "normal", "high"):
            raise ConfigError("limits.priority must be low, normal or high")
        bad = [m for m in lim.allowed_models if m.startswith("@") and m.lower() not in MODEL_CLASSES]
        if bad:
            raise ConfigError(f"limits.allowed_models: unknown class {bad[0]!r}; classes are @hub and @split")
        if self.tls.mode not in ("self-signed", "files", "off"):
            raise ConfigError(f"tls.mode must be self-signed, files or off (got {self.tls.mode!r})")
        if self.tls.mode == "files" and not (self.tls.cert_file and self.tls.key_file):
            raise ConfigError("tls.mode = 'files' requires tls.cert_file and tls.key_file")
        if self.tls.mode == "off" and not is_loopback_host(s.host):
            raise ConfigError(f"Plain HTTP is only allowed on a loopback address. gate.host = {s.host!r} requires TLS.")
        if self.tls.client_certs and (self.tls.mode == "off" or self.network.mode == "cloudflare"):
            raise ConfigError(
                "tls.client_certs needs the gate to terminate TLS itself "
                "(not tls.mode = 'off', not network.mode = 'cloudflare')"
            )
        if self.network.mode not in ("direct", "tailscale", "cloudflare", "letsencrypt"):
            raise ConfigError(f"unknown network.mode {self.network.mode!r}")
        if self.network.mode == "cloudflare" and not self.network.trusted_proxies:
            raise ConfigError(
                'network.mode = \'cloudflare\' needs network.trusted_proxies (usually ["127.0.0.1/32", "::1/128"] '
                "for a local cloudflared); otherwise every client looks like the tunnel and bans can't work"
            )
        for cidr in self.network.trusted_proxies:
            try:
                ipaddress.ip_network(cidr, strict=False)
            except ValueError as exc:
                raise ConfigError(f"invalid network.trusted_proxies entry {cidr!r}") from exc
        if s.public_url:
            validate_public_url(s.public_url)
        n = self.notify
        if n.ntfy_url and not n.ntfy_url.startswith("https://"):
            raise ConfigError("notify.ntfy_url must be an https:// URL")
        if bool(n.telegram_bot_token) != bool(n.telegram_chat_id):
            raise ConfigError("notify.telegram_bot_token and notify.telegram_chat_id go together")
        unknown_events = set(n.events) - set(NOTIFY_EVENTS)
        if unknown_events:
            raise ConfigError(f"unknown notify.events {sorted(unknown_events)}")
        p = self.pairing
        if p.ttl_seconds < 30 or p.ttl_seconds > 3600:
            raise ConfigError("pairing.ttl_seconds must be between 30 and 3600")
        if not (1 <= p.max_attempts <= 10):
            raise ConfigError("pairing.max_attempts must be between 1 and 10")
        if p.requests_per_minute_per_ip < 1:
            raise ConfigError("pairing.requests_per_minute_per_ip must be at least 1")
        g = self.geoip
        for name in ("allow_countries", "deny_countries"):
            codes = [c.strip().upper() for c in getattr(g, name)]
            if any(len(c) != 2 or not c.isascii() or not c.isalpha() for c in codes):
                raise ConfigError(f'geoip.{name} must be two-letter ISO country codes, e.g. ["DE", "FR"]')
            setattr(g, name, codes)
        if (g.allow_countries or g.deny_countries) and not g.database:
            raise ConfigError("geoip.allow_countries / deny_countries need geoip.database")

    # ----- derived values ------------------------------------------------------------

    @property
    def frontdoor_url(self) -> str:
        host = self.hub.host
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        if ":" in host:
            host = f"[{host}]"
        return f"http://{host}:{self.hub.port}"

    @property
    def gate_upstream(self) -> str:
        """Where the gate forwards: ``gate.upstream``, else the hub's front door."""
        return self.gate.upstream or self.frontdoor_url

    @property
    def base_url(self) -> str:
        """The gate's URL as devices see it (pairing links, QR codes)."""
        if self.gate.public_url:
            return self.gate.public_url.rstrip("/")
        scheme = "http" if self.tls.mode == "off" else "https"
        host = self.gate.host
        if host in ("0.0.0.0", "::"):
            host = "localhost"
        if ":" in host:
            host = f"[{host}]"
        return f"{scheme}://{host}:{self.gate.port}"

    @property
    def env_path(self) -> Path:
        return self.config_dir / ".env"

    @property
    def state_path(self) -> Path:
        return self.config_dir / "state.json"

    @property
    def hub_key_path(self) -> Path:
        return self.config_dir / "hub_key.pem"

    @property
    def logs_dir(self) -> Path:
        return self.config_dir / "logs"


def _loopback_url_port(name: str, url: str, why: str) -> int | None:
    """Check ``url`` is http(s) on a loopback host; returns its explicit port (or None)."""
    up = urlsplit(url)
    try:
        port = up.port
    except ValueError:
        raise ConfigError(f"invalid {name} {url!r}") from None
    if up.scheme not in ("http", "https") or not up.hostname:
        raise ConfigError(f"invalid {name} {url!r}")
    if not is_loopback_host(up.hostname):
        raise ConfigError(f"{name} must point at a loopback address ({why})")
    return port


def validate_public_url(url: str) -> None:
    """The URL devices use to reach the gate; it ends up in pairing links and QR codes."""
    if any(ch.isspace() or ord(ch) < 0x20 for ch in url) or len(url) > 200:
        raise ConfigError("gate.public_url must not contain whitespace or control characters")
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError for a bad port
    except ValueError as exc:
        raise ConfigError(f"gate.public_url is not a valid URL: {exc}") from None
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ConfigError("gate.public_url must look like https://host[:port]")
    if parts.scheme == "http" and not is_loopback_host(parts.hostname):
        raise ConfigError("gate.public_url must use https (pairing secrets travel in it)")
    if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ("", "/"):
        raise ConfigError("gate.public_url must be just scheme://host[:port] (no path, query, fragment or user)")


def is_loopback_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


# ----- reading values ------------------------------------------------------------------


def _coerce(value: typing.Any, hint: typing.Any, where: str, from_env: bool = False) -> typing.Any:
    """Coerce a TOML value or an env string to the dataclass field type.

    TOML values must already have the right type (``port = "9000"`` is a mistake worth reporting);
    only env strings are parsed. A whole float is accepted for an integer (``9443.0``), never
    truncated (``8443.5`` is a typo, not 8443).
    """
    origin = typing.get_origin(hint)
    if origin is list:
        item = (typing.get_args(hint) or (str,))[0]
        if from_env and isinstance(value, str):
            value = [v.strip() for v in value.split(",") if v.strip()]
        if not isinstance(value, list):
            raise ConfigError(f"{where} must be a list")
        return [_coerce(v, item, where, from_env) for v in value]
    if hint is bool:
        if isinstance(value, bool):
            return value
        if from_env and isinstance(value, str) and value.lower() in ("1", "true", "yes", "on"):
            return True
        if from_env and isinstance(value, str) and value.lower() in ("0", "false", "no", "off"):
            return False
        raise ConfigError(f"{where} must be a boolean (true or false)")
    if hint is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            return int(value)
        if from_env and isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                pass
        raise ConfigError(f"{where} must be a whole number")
    if hint is float:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        if from_env and isinstance(value, str):
            try:
                return float(value.strip())
            except ValueError:
                pass
        raise ConfigError(f"{where} must be a number")
    if hint is str:
        if not isinstance(value, str):
            raise ConfigError(f"{where} must be a string")
        return value
    raise ConfigError(f"unsupported config type for {where}")


def _apply(section_obj: typing.Any, data: dict, section: str, from_env: bool = False) -> None:
    hints = typing.get_type_hints(type(section_obj))
    known = {f.name for f in fields(section_obj)}
    for key, value in data.items():
        if key not in known:
            raise ConfigError(f"unknown config key {section}.{key}")
        setattr(section_obj, key, _coerce(value, hints[key], f"{section}.{key}", from_env))


def section_keys(cfg: typing.Any, sections: Iterable[str]) -> dict[str, set[str]]:
    """The keys each section of a config object knows."""
    return {s: {f.name for f in fields(getattr(cfg, s))} for s in sections}


# ----- the old formats -----------------------------------------------------------------

POWER_BAN_KEYS = {
    "ban_failures": "failures",
    "ban_window": "window_seconds",
    "ban_seconds": "ban_seconds",
    "max_ban_seconds": "max_ban_seconds",
}
# Ollama's own default address, where OllamaGate forwarded unless told otherwise.
GATE_DEFAULT_UPSTREAMS = {"http://127.0.0.1:11434", "http://localhost:11434"}


def translate_legacy(data: dict[str, typing.Any], gate_file: bool = False) -> tuple[dict[str, typing.Any], list[str]]:
    """A config dict from before the merge, in today's sections; plus a note for each translation.

    ``gate_file``: the file is OllamaGate's (it has ``[server]``, or lives in OllamaGate's
    old dir), so its ``[ollama]`` was where the gate forwarded to.
    """
    data = {k: dict(v) if isinstance(v, dict) else v for k, v in data.items()}
    notes: list[str] = []
    if "server" in data or (gate_file and "gate" not in data):
        if "server" in data:
            if "gate" in data:
                raise ConfigError("[server] is the old name of [gate]; keep only [gate]")
            data["gate"] = data.pop("server")
            notes.append("[server] is now [gate]")
        # An OllamaGate setup wants its gate: `ultraollama serve` runs it too.
        data.setdefault("gate", {}).setdefault("enabled", True)
        old = data.pop("ollama", None)
        if isinstance(old, dict):
            url = old.pop("url", None)
            if url is not None and str(url).rstrip("/") not in GATE_DEFAULT_UPSTREAMS:
                data.setdefault("gate", {})["upstream"] = url
            if url is not None:
                notes.append("OllamaGate's [ollama] url is now gate.upstream (empty = the hub's front door)")
            if old:
                data["ollama"] = old
        elif old is not None:
            data["ollama"] = old
    control = data.get("control")
    if isinstance(control, dict) and any(k in control for k in POWER_BAN_KEYS):
        bans = data.setdefault("bans", {}) if isinstance(data.get("bans", {}), dict) else {}
        for old_key, new_key in POWER_BAN_KEYS.items():
            if old_key in control:
                value = control.pop(old_key)
                bans.setdefault(new_key, value)  # an explicit [bans] value wins
                notes.append(f"control.{old_key} is now bans.{new_key}")
    return data, notes


def _legacy_env_name(prefix: str, section: str, key: str) -> tuple[str, str]:
    """An old ``OLLAMAGATE_*`` / ``OLLAMAPOWER_*`` (section, key) in today's names."""
    if prefix == LEGACY_ENV_PREFIX["gate"]:
        if section == "server":
            return "gate", key
        if section == "ollama" and key == "url":
            return "gate", "upstream"
    if prefix == LEGACY_ENV_PREFIX["power"] and section == "control" and key in POWER_BAN_KEYS:
        return "bans", POWER_BAN_KEYS[key]
    return section, key


def env_overrides(env: Mapping[str, str]) -> tuple[list[tuple[str, str, str, str]], list[str]]:
    """``(section, key, value, variable)`` for every config env var, old names translated.

    A ``ULTRAOLLAMA_*`` variable wins over an old one that sets the same key.
    """
    found: dict[tuple[str, str], tuple[str, str, str, str]] = {}
    notes: list[str] = []
    for prefix in (*LEGACY_ENV_PREFIX.values(), ENV_PREFIX):
        for name, value in env.items():
            if not name.startswith(prefix) or name in NON_CONFIG_ENV or "__" not in name:
                continue
            section, _, key = name[len(prefix) :].lower().partition("__")
            if prefix != ENV_PREFIX:
                section, key = _legacy_env_name(prefix, section, key)
                if (section, key) in found:
                    continue
                notes.append(f"{name} is an old name: use {ENV_PREFIX}{section.upper()}__{key.upper()}")
            found[(section, key)] = (section, key, value, name)
    return list(found.values()), notes


def apply_env(
    cfg: typing.Any,
    sections: Iterable[str],
    other: dict[str, set[str]],
    env: Mapping[str, str],
) -> list[tuple[str, str]]:
    """Apply the env overrides meant for ``cfg``; returns the (section, key)s set.

    The hub's config.toml and a helper's agent.toml read the same environment (and both have a ``[hub]``
    and a ``[llamacpp]`` section, with different keys), so a variable that belongs to the ``other`` file is
    skipped instead of failing every command on a machine that runs both. A name neither file knows is
    still an error: a typo must not silently do nothing.
    """
    own = section_keys(cfg, sections)
    applied = []
    overrides, notes = env_overrides(env)
    for section, key, value, name in overrides:
        if key in own.get(section, ()):
            _apply(getattr(cfg, section), {key: value}, section, from_env=True)
            applied.append((section, key))
        elif key in other.get(section, ()) or (section in other and section not in own):
            continue
        elif section in own:
            raise ConfigError(f"unknown config key {section}.{key} in env var {name}")
        else:
            raise ConfigError(f"unknown config section in env var {name}")
    if hasattr(cfg, "notes"):
        cfg.notes.extend(notes)
    return applied


# ----- loading -------------------------------------------------------------------------


def read_toml(path: Path) -> dict[str, typing.Any]:
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except OSError as exc:  # missing, a directory, no permission, ...
        raise ConfigError(f"cannot read {path}: {exc.strerror or exc}") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from None


def apply_data(cfg: Config, data: Mapping[str, typing.Any]) -> None:
    for section, values in data.items():
        if section not in SECTIONS or not isinstance(values, dict):
            raise ConfigError(f"unknown config section [{section}]")
        _apply(getattr(cfg, section), values, section)


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None, program: str = "power") -> Config:
    """Load config from ``path`` (or the config dir's config.toml) and env overrides, then validate.

    ``program`` ("gate" or "power") decides which old config dir and env var name still count.
    """
    env = os.environ if env is None else env
    cfg = Config()
    cfg.config_dir, cfg.notes = resolve_config_dir(program, env)
    explicit = path is not None
    path = path or cfg.config_dir / "config.toml"
    if explicit or path.exists():
        if explicit and not path.exists():
            raise ConfigError(f"{path} does not exist")
        data = read_toml(path)
        in_gate_dir = program == "gate" and _same_dir(path.parent, legacy_config_dir("gate"))
        data, notes = translate_legacy(data, gate_file=in_gate_dir)
        if notes:
            cfg.notes.append(f"{path} uses names from before UltraOllama ({'; '.join(notes)}); {MIGRATE_HINT}")
        apply_data(cfg, data)
    from .power.agent.config import SECTIONS as AGENT_SECTIONS
    from .power.agent.config import AgentConfig

    apply_env(cfg, SECTIONS, section_keys(AgentConfig(), AGENT_SECTIONS), env)
    if cfg.network.mode == "cloudflare" and not cfg.network.trusted_proxies:
        # A local cloudflared connects over loopback; trust it (and only it).
        cfg.network.trusted_proxies = ["127.0.0.1/32", "::1/128"]
    cfg.validate()
    return cfg


def _same_dir(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return False
