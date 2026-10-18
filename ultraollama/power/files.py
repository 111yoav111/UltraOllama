"""OllamaPower's secret files: the ``.env`` cluster token and the hub's key.

They are written with the shared owner-only helpers (``common/files.py``):
readable by the owner only, replaced atomically.
"""

from __future__ import annotations

import os
from pathlib import Path

# The owner-only file helpers are shared with the gate; re-exported here for OllamaPower's modules.
from ..common.files import POSIX as POSIX
from ..common.files import permission_problem as permission_problem
from ..common.files import private_dir as private_dir
from ..common.files import write_private as write_private
from .core.auth import LEGACY_TOKEN_ENV, TOKEN_ENV, token_weakness

# ----- .env ----------------------------------------------------------------------------


def read_env_file(path: Path) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines (optional quotes, ``#`` comments). Missing file = empty."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_token(env_path: Path, environ: dict[str, str] | None = None) -> str | None:
    """The cluster token: the environment wins over the ``.env`` file."""
    return token_and_source(env_path, environ)[0]


def token_and_source(env_path: Path, environ: dict[str, str] | None = None) -> tuple[str | None, str]:
    """(token, ``"environment"`` or ``"file"``): the environment wins over the ``.env`` file."""
    environ = dict(os.environ) if environ is None else environ
    for name in (TOKEN_ENV, LEGACY_TOKEN_ENV):
        if environ.get(name):
            return environ[name], "environment"
    return file_token(env_path), "file"


def file_token(env_path: Path) -> str | None:
    """The token in ``.env`` (under its new or its old name)."""
    values = read_env_file(env_path)
    return values.get(TOKEN_ENV) or values.get(LEGACY_TOKEN_ENV) or None


def token_problem(env_path: Path, environ: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    """(the token if usable, else None; what is wrong with it, naming where it came from, else None).

    The same strength rule applies wherever the token comes from: a short ``OLLAMAPOWER_TOKEN`` in the
    environment is as unusable as a short one in ``.env``.
    """
    token, source = token_and_source(env_path, environ)
    weakness = token_weakness(token)
    if weakness is None:
        return token, None
    if token is None:
        return None, f"{TOKEN_ENV} is not set (neither in the environment nor in {env_path})"
    where = "in the environment" if source == "environment" else f"in {env_path}"
    return None, f"{TOKEN_ENV} {where} {weakness}"


def token_fix(env_path: Path, environ: dict[str, str] | None = None) -> str:
    """What the hub's owner should do about the problem ``token_problem`` reported."""
    token, source = token_and_source(env_path, environ)
    if token is None:
        return "run `ultraollama power init`"
    if source == "environment":
        name = TOKEN_ENV if (environ if environ is not None else os.environ).get(TOKEN_ENV) else LEGACY_TOKEN_ENV
        return f"unset {name} (or set it to a strong token)"
    return "run `ultraollama power init --rotate-token`"


def write_token(env_path: Path, token: str) -> None:
    """Write (or replace) the token line in ``.env``, keeping any other lines."""
    lines = []
    try:
        lines = [
            ln
            for ln in env_path.read_text(encoding="utf-8").splitlines()
            if ln.partition("=")[0].strip().removeprefix("export ").strip() not in (TOKEN_ENV, LEGACY_TOKEN_ENV)
        ]
    except FileNotFoundError:
        pass
    lines.append(f'{TOKEN_ENV}="{token}"')
    write_private(env_path, ("\n".join(lines) + "\n").encode("utf-8"))


# ----- the hub's RSA key ---------------------------------------------------------------


def load_or_create_hub_key(path: Path):  # -> rsa.RSAPrivateKey
    """The hub's long-lived control-plane key. Agents pin its fingerprint, so it must persist."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from .core.encrypt_layer import generate_rsa_keypair

    if path.exists():
        problem = permission_problem(path)
        if problem:
            raise OSError(f"{path} {problem}; refusing to use it (chmod 600)")
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise OSError(f"{path} is not an RSA private key")
        return key
    key = generate_rsa_keypair()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    write_private(path, pem)
    return key
