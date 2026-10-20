"""Pairing helpers the gate's way: a one-time code, QR or link instead of copying the cluster token.

The owner opens a window on the hub (``ultraollama power nodes pair``, or ``a``
on the Helpers tab). It holds a short code to type and a long secret for the
link and QR, which also carry the hub key's fingerprint. A helper joins with
either; the window closes on first use, on expiry, or after too many wrong
tries.

**The code never crosses the wire, and it authenticates both ends.** The helper
sends ``proof("helper", secret, fingerprint_it_sees, node_id)``, an HMAC keyed
by the code or link secret. A machine in the middle shows the helper its own
key, so the proof it relays is bound to the wrong fingerprint and the real hub
refuses it. The hub answers with ``proof("hub", ...)``, which only something
that knows the code can compute, so a fake hub can't make the helper trust it.
Only then does the helper pin the hub's key - the code replaces comparing the
fingerprint by eye (the link carries the fingerprint too, so it is pinned up
front). An eavesdropper sees an HMAC of a 10-character code: guessing it
offline takes far longer than a window stays open.

Success gives the helper **its own token**. The hub keeps only its SHA-256, per
node, in ``state.json``; revoking a helper deletes it, kicks the helper and
refuses that node id from then on, even with the shared cluster token.
``control.allow_cluster_token = false`` turns the shared token off once every
helper is paired.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

LINK_SCHEME = "ultraollama-helper"
# No 0/O, 1/I/L: easy to read out and type. 31 symbols, 10 of them: ~49.5 bits.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 10
TOKEN_PREFIX = "uh_"
# Wrong proofs a window takes before it closes, as a multiple of pairing.max_attempts (which disables the code).
LINK_ATTEMPTS_FACTOR = 10


class PairingError(ValueError):
    """A pairing code or link that can't be used."""


def normalize_code(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch.isalnum())


def format_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def proof(role: str, secret: str, fingerprint: str, node_id: str) -> str:
    """``role`` is "helper" or "hub"; ``secret`` the code (any spelling) or the link secret."""
    key = normalize_code(secret) if len(secret) <= 2 * CODE_LENGTH else secret
    message = f"ultraollama-helper-{role}:{fingerprint.lower()}:{node_id}".encode()
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def _is_proof(value: object) -> bool:
    """A proof is 64 lowercase hex characters (anything else is a wrong try, never a crash)."""
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def make_link(host: str, port: int, fingerprint: str, secret: str) -> str:
    host = f"[{host}]" if ":" in host else host
    return f"{LINK_SCHEME}://{host}:{port}/#fp={fingerprint}&s={secret}"


@dataclass
class JoinInfo:
    """What a helper needs to join: where the hub is, the code or link secret, maybe the key to pin."""

    secret: str
    address: str = ""
    port: int = 0
    fingerprint: str = ""


def parse_join(value: str) -> JoinInfo:
    """A pairing link (``ultraollama-helper://host:port/#fp=..&s=..``) or a bare code."""
    value = value.strip()
    if value.startswith(LINK_SCHEME + "://"):
        parts = urlsplit(value)
        params = parse_qs(parts.fragment)
        secret, fingerprint = params.get("s", [""])[0], params.get("fp", [""])[0].lower()
        try:
            port = parts.port
        except ValueError:
            port = None
        if not (parts.hostname and port and len(secret) >= 32 and len(fingerprint) == 64):
            raise PairingError("that pairing link is incomplete; copy it again from the hub")
        if any(c not in "0123456789abcdef" for c in fingerprint):
            raise PairingError("that pairing link has a broken fingerprint; copy it again from the hub")
        return JoinInfo(secret, parts.hostname, port, fingerprint)
    code = normalize_code(value)
    if len(code) != CODE_LENGTH or any(c not in CODE_ALPHABET for c in code):
        raise PairingError(f"a pairing code is {CODE_LENGTH} letters and digits, like ABCDE-FGH23")
    return JoinInfo(code)


@dataclass
class PairingWindow:
    code: str
    secret: str
    created_at: float
    expires_at: float
    max_attempts: int
    attempts: int = 0
    code_disabled: bool = False  # too many wrong codes; the link secret still works

    def open(self, now: float | None = None) -> bool:
        return (time.time() if now is None else now) < self.expires_at


@dataclass
class HelperPairing:
    """The hub's pairing window (at most one) and its per-helper credentials (in ``state.json``)."""

    state: Any  # power.state.StateStore, or None (tests without a state file)
    fingerprint: str
    window: PairingWindow | None = None
    _memory: dict[str, Any] = field(default_factory=dict)

    # ----- the window ----------------------------------------------------------------

    def open_window(self, ttl: float, max_attempts: int) -> PairingWindow:
        now = time.time()
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        self.window = PairingWindow(code, secrets.token_urlsafe(32), now, now + ttl, max_attempts)
        return self.window

    def close_window(self) -> bool:
        was_open = self.window is not None and self.window.open()
        self.window = None
        return was_open

    def redeem(self, given: object, node_id: str, now: float | None = None) -> str | None:
        """Check a helper's proof; on success close the window and return the secret it used.

        Like the gate's pairing: ``max_attempts`` wrong tries disable the short code, but the
        256-bit link secret keeps working (anyone who notices a window could otherwise close it
        with a few junk proofs), until ``LINK_ATTEMPTS_FACTOR`` times as many close the window.
        """
        w = self.window
        if w is None or not w.open(now):
            return None
        if _is_proof(given):
            for secret in (w.secret, *(() if w.code_disabled else (w.code,))):
                expected = proof("helper", secret, self.fingerprint, node_id)
                if hmac.compare_digest(given.encode(), expected.encode()):  # type: ignore[union-attr]
                    self.window = None
                    return secret
        w.attempts += 1
        if w.attempts >= w.max_attempts:
            w.code_disabled = True
        if w.attempts >= w.max_attempts * LINK_ATTEMPTS_FACTOR:
            self.window = None  # far too many wrong tries: the owner opens a new one
        return None

    # ----- credentials ---------------------------------------------------------------

    def _store(self) -> dict[str, Any]:
        data = self.state.data if self.state is not None else self._memory
        helpers = data.setdefault("helpers", {})
        if not isinstance(helpers, dict):
            helpers = data["helpers"] = {}
        helpers.setdefault("tokens", {})
        helpers.setdefault("revoked", {})
        return helpers

    def _save(self) -> None:
        if self.state is not None:
            self.state.save_soon()

    def issue(self, node_id: str, name: str) -> str:
        token = TOKEN_PREFIX + secrets.token_urlsafe(32)
        store = self._store()
        store["tokens"][node_id] = {"hash": hash_token(token), "name": name[:64], "paired_at": time.time()}
        store["revoked"].pop(node_id, None)
        self._save()
        return token

    def check(self, node_id: str, token: str) -> bool:
        entry = self._store()["tokens"].get(node_id)
        if not isinstance(entry, dict) or not isinstance(entry.get("hash"), str) or not token:
            return False
        return hmac.compare_digest(entry["hash"], hash_token(token))

    def credentials(self) -> dict[str, dict[str, Any]]:
        """node id -> {"name", "paired_at"} of every helper with its own token (never the hash)."""
        return {
            node_id: {"name": e.get("name", ""), "paired_at": e.get("paired_at")}
            for node_id, e in self._store()["tokens"].items()
            if isinstance(e, dict)
        }

    def paired(self, node_id: str) -> bool:
        return node_id in self._store()["tokens"]

    def revoked(self, node_id: str) -> bool:
        return node_id in self._store()["revoked"]

    def revoke(self, node_id: str) -> None:
        store = self._store()
        store["tokens"].pop(node_id, None)
        store["revoked"][node_id] = time.time()
        self._save()

    def view(self) -> dict[str, Any] | None:
        w = self.window
        if w is None or not w.open():
            return None
        return {
            "code": None if w.code_disabled else format_code(w.code),
            "expires_at": w.expires_at,
            "attempts_left": max(0, w.max_attempts - w.attempts),
        }
