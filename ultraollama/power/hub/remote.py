"""Helpers outside the LAN (experimental, off by default): ``control.remote_helpers = "tailscale"``.

A helper at a friend's house or at the office joins the hub over Tailscale,
the gate's recommended network mode. With the setting off (the default)
nothing changes: helpers come from ``control.allowed_networks`` as before.
With ``"tailscale"``:

* the hub checks at start that Tailscale is up and hands out pairing links
  with its tailnet name, so a remote helper joins with just the link;
* a helper is **remote** when it connects from a tailnet address; any other
  address outside the LAN ranges is refused, whatever ``allowed_networks``
  says (Tailscale is the only way in from outside);
* a remote helper must be **paired** (its own token, from a code or link):
  the shared cluster token is for the LAN only;
* its RPC tunnel is always ``secure`` (encrypted by the hub, on top of
  WireGuard), never ``direct``;
* it is a **last resort** in a plan: layers go to it only when the model
  doesn't fit on the hub and the LAN helpers. Automatic split mode still
  needs a benchmark showing it faster than Ollama (``plans.py``), and a
  remote helper's round trip counts in every prediction.

Honest expectations: every token crosses the network to each helper at
least once, so at 30 ms round trip a plan with one remote helper can't
exceed ~16 tokens/s however fast its GPU. Dense models that fit locally are
nearly always faster without it. The realistic case is a big **MoE** model
(few active weights per token) that otherwise doesn't fit at all or runs
from disk.
"""

from __future__ import annotations

import ipaddress

REMOTE_MODES = ("off", "tailscale")
# Tailscale's address ranges (checked before the private ones: the IPv6 range is inside fc00::/7).
TAILNET = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]
LAN = [
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
]


def where(ip: str) -> str:
    """``"lan"``, ``"tailnet"`` or ``"internet"`` for a helper's address."""
    try:
        addr = ipaddress.ip_address(ip.strip("[]"))
    except ValueError:
        return "internet"
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if any(addr in net for net in TAILNET):
        return "tailnet"
    if any(addr in net for net in LAN):
        return "lan"
    return "internet"


def admission_problem(mode: str, place: str, paired: bool) -> str:
    """Why a helper from ``place`` (``where(ip)``) may not join under ``mode`` ("" if it may).

    ``paired``: it has its own token.
    """
    if mode != "tailscale":
        return ""
    if place == "internet":
        return "helpers outside the LAN must connect over Tailscale (control.remote_helpers = 'tailscale')"
    if place == "tailnet" and not paired:
        return (
            "a helper outside the LAN must be paired with a code or link (ultraollama power nodes pair); "
            "the cluster token works on the LAN only"
        )
    return ""
