"""One identity model: everything paired is a device with roles.

A **client** uses models through the gate (a phone, a laptop); a **helper**
lends its GPU or CPU to the hub. A PC that does both is one device with both
roles once the owner links its two credentials (``ultraollama devices link``).
There is one list, one revoke and one audit log for all of them.

The credentials stay where each part keeps them, so neither part's security
model changes: a client's token lives only in the gate's memory (a restart
unpairs every device, by design), a helper's token is a hash in the hub's
``state.json`` (helpers rejoin after a restart). Links are in memory, like the
clients they point at. This module is the view over both:

* ``list()`` merges the gate's devices and the hub's helpers;
* ``revoke()`` revokes every role of a device, through each part's own path
  (the gate cuts the client's streams, the hub drops the helper's token and
  connection), so each still writes its own audit entry;
* the hub's helper events are copied into the gate's audit log, metadata only:
  which helper, from which address, what happened. Never a token or a prompt.

``ultraollama serve`` builds one with the gate's admin and the hub; with the
gate alone it lists clients only.
"""

from __future__ import annotations

from typing import Any

CLIENT, HELPER = "client", "helper"
ROLES = (CLIENT, HELPER)

# The hub's helper events that go into the audit log, under these names.
HELPER_EVENTS = {
    "helper_paired": "helper_paired",
    "helper_revoked": "helper_revoked",
    "node_join": "helper_connected",
    "node_leave": "helper_disconnected",
    "node_kicked": "helper_kicked",
    "node_forgotten": "helper_forgotten",
    "node_incompatible": "helper_incompatible",
    "node_paused": "helper_paused",
    "node_resumed": "helper_resumed",
}
# Unauthenticated noise from the control plane: rate-limited like the gate's failed logins.
NOISY_EVENTS = {"auth_failed": "helper_auth_failed"}
# The only fields copied from a hub event (metadata; everything else is dropped).
AUDIT_FIELDS = ("name", "reason", "agent_version")


class IdentityError(ValueError):
    """No such device, an ambiguous reference, or an action that doesn't apply."""


class Identities:
    def __init__(self, gate_admin: Any, hub: Any = None) -> None:
        self.admin = gate_admin
        self.state = gate_admin.state
        self.hub = hub
        self.links: dict[str, str] = {}  # client device id -> helper node id
        if hub is not None:
            hub.event_listeners.append(self.on_hub_event)
            self.state.quota_bonus = self.quota_bonus

    # ----- the hub's events into the one audit log -----------------------------------------

    def on_hub_event(self, kind: str, fields: dict[str, Any]) -> None:
        detail = {k: fields[k] for k in AUDIT_FIELDS if fields.get(k) not in (None, "")}
        if kind in NOISY_EVENTS:
            self.state.audit_noisy(NOISY_EVENTS[kind], ip=fields.get("ip"), role=HELPER, **detail)
        elif kind in HELPER_EVENTS:
            node_id = fields.get("node")
            self.state.audit(
                HELPER_EVENTS[kind],
                ip=fields.get("ip"),
                device_id=node_id if isinstance(node_id, str) else None,
                role=HELPER,
                **detail,
            )

    # ----- the one list ----------------------------------------------------------------------

    def _helpers(self) -> dict[str, dict[str, Any]]:
        """Every helper the hub knows: connected or not, paired with a code or the cluster token."""
        if self.hub is None:
            return {}
        pairing = self.hub.control.pairing if self.hub.control is not None else None
        helpers: dict[str, dict[str, Any]] = {}
        for node in self.hub.registry.nodes.values():
            helpers[node.node_id] = {
                "id": node.node_id,
                "name": node.name,
                "status": "revoked" if pairing and pairing.revoked(node.node_id) else node.status,
                "credential": "own token" if pairing and pairing.paired(node.node_id) else "cluster token",
                "remote": node.remote,
                "lent_today": self.hub.ledger.lent(node.node_id),
                "last_seen": node.last_seen,
                "last_ip": node.ip or None,
            }
        if pairing is not None:
            for node_id, entry in pairing.credentials().items():
                helpers.setdefault(
                    node_id,
                    {
                        "id": node_id,
                        "name": entry.get("name") or node_id[:8],
                        "status": "offline",
                        "credential": "own token",
                        "remote": False,
                        "lent_today": self.hub.ledger.lent(node_id),
                        "last_seen": None,
                        "last_ip": None,
                    },
                )
        return helpers

    def list(self, role: str | None = None) -> list[dict[str, Any]]:
        if role is not None and role not in ROLES:
            raise IdentityError(f"role is {' or '.join(ROLES)}")
        helpers = self._helpers()
        rows: list[dict[str, Any]] = []
        for device in self.state.list_devices():
            row = {
                "id": device.id,
                "name": device.name,
                "roles": [CLIENT],
                "status": device.status.value,
                "last_seen": device.last_seen,
                "last_ip": device.last_ip,
                "client": {
                    "status": device.status.value,
                    "paired_via": device.paired_via,
                    "bonus_today": self.quota_bonus(device.id),
                },
                "helper": None,
            }
            helper = helpers.pop(self.links.get(device.id, ""), None)
            if helper is not None:
                row["roles"].append(HELPER)
                row["helper"] = helper
                row["last_seen"], row["last_ip"] = _latest(row, helper)
            rows.append(row)
        for helper in helpers.values():
            rows.append(
                {
                    "id": helper["id"],
                    "name": helper["name"],
                    "roles": [HELPER],
                    "status": helper["status"],
                    "last_seen": helper["last_seen"],
                    "last_ip": helper["last_ip"],
                    "client": None,
                    "helper": helper,
                }
            )
        return [r for r in rows if role is None or role in r["roles"]]

    def find(self, ref: str) -> dict[str, Any]:
        """By id, unique id prefix (>= 4 characters) or exact name (case-insensitive)."""
        if not isinstance(ref, str) or not ref:
            raise IdentityError("device id or name required")
        rows = self.list()

        def ids(r: dict[str, Any]) -> set[str]:
            return {r["id"], (r["helper"] or {}).get("id") or r["id"]}

        for matches in (
            [r for r in rows if ref in ids(r)],
            [r for r in rows if r["name"].lower() == ref.lower()],
            [r for r in rows if len(ref) >= 4 and any(i.startswith(ref) for i in ids(r))],
        ):
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise IdentityError(f"{ref!r} matches {len(matches)} devices; use more of the id")
        raise IdentityError(f"no device {ref!r}")

    # ----- the one revoke --------------------------------------------------------------------

    def revoke(self, ref: str) -> dict[str, Any]:
        """Revoke every role: the client must pair again, the helper too (with a new code)."""
        row = self.find(ref)
        note = ""
        if row["client"] is not None and row["client"]["status"] != "revoked":
            self.admin.revoke(row["id"])
        if row["helper"] is not None and row["helper"]["status"] != "revoked":
            node = self.hub.registry.nodes.get(row["helper"]["id"])
            if self.hub.control is None:
                raise IdentityError("the hub's control plane is off; nothing to revoke a helper from")
            if node is None:  # paired but never connected since this start
                self.hub.control.pairing.revoke(row["helper"]["id"])
                self.hub.event("helper_revoked", node=row["helper"]["id"], name=row["helper"]["name"])
            else:
                note = self.hub.control.revoke(node)
        self.links.pop(row["id"], None)
        after = self.find(row["id"]) if row["client"] is not None else {**row, "status": "revoked"}
        return {**after, "note": note}

    # ----- linking a client and a helper into one device -------------------------------------

    def link(self, client_ref: str, helper_ref: str) -> dict[str, Any]:
        client, helper = self.find(client_ref), self.find(helper_ref)
        if client["client"] is None:
            raise IdentityError(f"{client['name']!r} isn't a paired client device")
        if helper["helper"] is None or helper["client"] is not None:
            raise IdentityError(f"{helper['name']!r} isn't a helper on its own")
        if client["helper"] is not None:
            raise IdentityError(f"{client['name']!r} is already linked to a helper; unlink it first")
        self.links[client["id"]] = helper["id"]
        self.state.audit("admin_link", device_id=client["id"], helper=helper["id"], role=CLIENT)
        return self.find(client["id"])

    def unlink(self, ref: str) -> dict[str, Any]:
        row = self.find(ref)
        if row["client"] is None or row["helper"] is None:
            raise IdentityError(f"{row['name']!r} isn't linked")
        del self.links[row["id"]]
        self.state.audit("admin_unlink", device_id=row["id"], helper=row["helper"]["id"], role=CLIENT)
        return self.find(row["id"])

    # ----- lend and borrow -------------------------------------------------------------------

    def quota_bonus(self, device_id: str) -> int:
        """Extra tokens today: ``limits.lend_bonus`` of what this device's own helper lent to others."""
        limits = self.admin.config.limits
        node_id = self.links.get(device_id)
        if self.hub is None or node_id is None or limits.lend_bonus <= 0:
            return 0
        bonus = int(self.hub.ledger.lent(node_id, excluding=device_id) * limits.lend_bonus)
        return min(bonus, limits.lend_bonus_max) if limits.lend_bonus_max else bonus

    # ----- the one audit log -----------------------------------------------------------------

    def role_of(self, entry: Any) -> str | None:
        """Which role an audit entry is about: the helper's events say so; a client is a gate device."""
        if entry.detail.get("role") in ROLES:
            return entry.detail["role"]
        if entry.device_id and self.state.get_device(entry.device_id) is not None:
            return CLIENT
        return None

    def audit(self, role: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if role is not None and role not in ROLES:
            raise IdentityError(f"role is {' or '.join(ROLES)}")
        entries = [(e, self.role_of(e)) for e in self.state.audit_log]
        return [
            {"ts": e.ts, "event": e.event, "role": r, "ip": e.ip, "device_id": e.device_id, "detail": e.detail}
            for e, r in entries
            if role is None or r == role
        ][-limit:]


def _latest(a: dict[str, Any], b: dict[str, Any]) -> tuple[float | None, str | None]:
    """The more recent (last_seen, last_ip) of a client and its helper."""
    return max((a["last_seen"], a["last_ip"]), (b["last_seen"], b["last_ip"]), key=lambda x: x[0] or 0)
