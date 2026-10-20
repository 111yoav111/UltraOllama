"""Setup checks: is Ollama exposed beyond loopback, is TLS sane, etc."""

from __future__ import annotations

import os
import stat
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from ..common.doctor import Finding, local_ip_addresses, reachable_on
from .config import Config, is_loopback_host


def ollama_exposed_on(port: int, timeout: float = 0.5) -> list[str]:
    """Return the non-loopback addresses on which something accepts connections on ``port``."""
    return reachable_on(local_ip_addresses(), port, timeout)


OLLAMA_FIX = "Bind Ollama to loopback: set OLLAMA_HOST=127.0.0.1 and restart Ollama."


def check_ollama_binding(config: Config) -> list[Finding]:
    findings = []
    env_host = os.environ.get("OLLAMA_HOST", "")
    if env_host:
        host = urlsplit(env_host if "://" in env_host else f"http://{env_host}").hostname or ""
        if host and not is_loopback_host(host):
            findings.append(Finding("error", f"OLLAMA_HOST is set to {env_host!r} (not loopback)", OLLAMA_FIX))
    # Where the gate forwards (the hub's front door, or Ollama itself without a hub) and the real Ollama.
    ports = sorted({urlsplit(url).port or 11434 for url in (config.gate_upstream, config.ollama.url)})
    for port in ports:
        exposed = ollama_exposed_on(port)
        if exposed:
            findings.append(Finding("error", f"Ollama port {port} is reachable on {', '.join(exposed)}", OLLAMA_FIX))
    if not findings:
        findings.append(Finding("ok", "Ollama is not reachable on non-loopback interfaces"))
    return findings


def _owner_only(path: Path) -> bool:
    if sys.platform == "win32":
        return True  # POSIX modes don't apply; rely on the per-user profile directory ACLs
    mode = path.stat().st_mode
    return not (mode & (stat.S_IRWXG | stat.S_IRWXO))


def check_files(config: Config, config_file: Path | None = None, check_root: bool = True) -> list[Finding]:
    """``config_file``: the config actually in use (default: config.toml in the config dir)."""
    findings = []
    for path in (config_file or config.config_dir / "config.toml", config.config_dir / "tls" / "key.pem"):
        if path.exists() and not _owner_only(path):
            findings.append(Finding("warn", f"{path} is readable by other users", f"chmod 600 {path}"))
    if check_root and hasattr(os, "geteuid") and os.geteuid() == 0:
        findings.append(Finding("error", "Running as root", "Run UltraOllama as a normal user."))
    return findings


def check_config(config: Config) -> list[Finding]:
    findings = []
    if config.logging.log_content:
        # Reserved key, still accepted so existing files load; it does nothing.
        findings.append(
            Finding(
                "warn", "logging.log_content has no effect", "Prompts and responses are never logged; remove the key."
            )
        )
    if config.gate.host in ("0.0.0.0", "::") and config.network.mode == "direct":
        findings.append(
            Finding(
                "warn",
                "Listening on all interfaces",
                "Bind to a specific interface (e.g. your Tailscale IP) if possible.",
            )
        )
    return findings


def check_ollama_running(config: Config) -> list[Finding]:
    """Is Ollama (or the hub in front of it) answering where the gate forwards?"""
    import httpx

    url = config.gate_upstream
    try:
        r = httpx.get(url.rstrip("/") + "/api/version", timeout=3, trust_env=False)
        version = r.json().get("version", "?")
    except (httpx.HTTPError, ValueError, AttributeError):
        fix = "Start UltraOllama (uo serve) or Ollama (ollama serve), or set gate.upstream."
        return [Finding("error", f"Ollama is not answering at {url}", fix)]
    return [Finding("ok", f"Ollama {version} is running at {url}")]


def check_tls(config: Config) -> list[Finding]:
    """Certificate present, not about to expire, and valid for the public name."""
    import datetime as dt

    from cryptography import x509

    if config.tls.mode == "off":
        return [Finding("ok", "Plain HTTP on loopback only (TLS terminates at the tunnel)")]
    if config.tls.mode == "files":
        cert_path, key_path = Path(config.tls.cert_file), Path(config.tls.key_file)
    elif config.network.mode == "tailscale":
        cert_path, key_path = config.config_dir / "tls" / "tailscale.crt", config.config_dir / "tls" / "tailscale.key"
        if not cert_path.exists():
            return [Finding("ok", "The Tailscale certificate will be fetched on first start")]
    else:
        cert_path, key_path = config.config_dir / "tls" / "cert.pem", config.config_dir / "tls" / "key.pem"
        if not cert_path.exists():
            return [Finding("ok", "A self-signed certificate will be created on first start")]
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except (OSError, ValueError) as exc:
        return [Finding("error", f"Cannot read certificate {cert_path}: {exc}", "Check tls.cert_file.")]
    findings = []
    if not key_path.exists():
        findings.append(Finding("error", f"Private key {key_path} is missing", "Check tls.key_file."))
    elif not _owner_only(key_path):
        findings.append(Finding("warn", f"{key_path} is readable by other users", f"chmod 600 {key_path}"))
    not_after = getattr(cert, "not_valid_after_utc", None) or cert.not_valid_after.replace(tzinfo=dt.UTC)
    days = (not_after - dt.datetime.now(dt.UTC)).days
    if days < 0:
        findings.append(
            Finding("error", "The TLS certificate has expired", "Renew it (certbot renew / tailscale cert).")
        )
    elif days < 14:
        findings.append(Finding("warn", f"The TLS certificate expires in {days} days", "Renew it soon."))
    else:
        findings.append(Finding("ok", f"TLS certificate valid for {days} more days"))
    host = urlsplit(config.base_url).hostname or ""
    if config.network.mode == "tailscale" and not config.gate.public_url:
        host = ""  # filled in from Tailscale at start-up, matching the certificate it issues
    try:
        sans = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = [n.lower() for n in sans.get_values_for_type(x509.DNSName)]
        names += [str(ip) for ip in sans.get_values_for_type(x509.IPAddress)]
    except x509.ExtensionNotFound:
        names = []
    matches = host.lower() in names or any(
        n.startswith("*.") and host.lower().endswith(n[1:]) and host.count(".") == n.count(".") for n in names
    )
    if host and not matches:
        findings.append(
            Finding(
                "warn", f"The certificate is not valid for {host}", "Add it to tls.extra_sans or fix gate.public_url."
            )
        )
    return findings


def check_network_mode(config: Config) -> list[Finding]:
    import shutil

    mode = config.network.mode
    findings = []
    if mode == "tailscale":
        from .network import tailscale_info

        try:
            info = tailscale_info()
        except Exception as exc:  # noqa: BLE001 - report whatever went wrong
            return [Finding("error", f"Tailscale: {exc}", "Install Tailscale and run `tailscale up`.")]
        findings.append(Finding("ok", f"Tailscale is running as {info.dns_name} ({info.ipv4 or info.ipv6})"))
        return findings  # host, public URL and certificate are derived from Tailscale at start-up
    if is_loopback_host(urlsplit(config.base_url).hostname or "") and mode != "cloudflare":
        findings.append(
            Finding(
                "warn",
                f"Pairing links will point at {config.base_url}, which other devices can't reach",
                "Set gate.public_url (and gate.host), or use network.mode = 'tailscale'.",
            )
        )
    if mode == "cloudflare":
        if shutil.which("cloudflared") is None:
            findings.append(
                Finding("warn", "cloudflared was not found on this machine", "Install cloudflared and run your tunnel.")
            )
        findings.append(
            Finding(
                "ok",
                f"Tunnel target should be http{'s' if config.tls.mode != 'off' else ''}://"
                f"{config.gate.host}:{config.gate.port}",
            )
        )
    if mode == "direct" and config.tls.mode == "self-signed":
        findings.append(
            Finding(
                "warn",
                "Direct mode with a self-signed certificate: every phone will show a browser warning",
                "Consider network.mode = 'tailscale' (easiest, most secure) or a real certificate.",
            )
        )
    return findings


def check_geoip(config: Config) -> list[Finding]:
    if not config.geoip.database:
        return []
    from . import geoip

    try:
        geo = geoip.load(config.geoip)
    except (OSError, ValueError) as exc:
        return [Finding("error", f"GeoIP database can't be opened: {exc}", "Fix or remove geoip.database.")]
    meta = geo.reader.metadata()
    age_days = (time.time() - meta.build_epoch) / 86400
    if age_days > 62:
        return [
            Finding("warn", f"GeoIP database is {age_days:.0f} days old", "Download a fresh one (they update monthly).")
        ]
    return [Finding("ok", f"GeoIP database loaded ({meta.database_type}, {age_days:.0f} days old)")]


def run_all(config: Config, config_file: Path | None = None, with_hub: bool = False) -> list[Finding]:
    """Every check. ``with_hub``: the hub's doctor runs too (``uo doctor``) and already checks Ollama's
    port, whether it answers and running as root, so those aren't repeated (with other words)."""
    shared = [] if with_hub else check_ollama_running(config) + check_ollama_binding(config)
    return (
        shared
        + check_tls(config)
        + check_network_mode(config)
        + check_files(config, config_file, check_root=not with_hub)
        + check_config(config)
        + check_geoip(config)
    )
