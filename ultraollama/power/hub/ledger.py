"""Lend and borrow: how many tokens each helper helped generate today, and for whom.

Split mode credits every helper of the session with the request's tokens
(prompt and answer, from the native API's final chunk) under the device that
asked (its id, "" for a client on this machine). ``identities.Identities``
turns that into a bigger daily quota for a device whose own PC lends compute
(``limits.lend_bonus``). Lending to yourself doesn't count.

In memory only, like the gate's usage counters: a restart starts every day
from zero. Only counts are kept, never what was asked.
"""

from __future__ import annotations

import time
from collections import defaultdict

KEEP_DAYS = 2  # today, and yesterday for a request that ends just after midnight


def today() -> str:
    return time.strftime("%Y-%m-%d")


class LendingLedger:
    def __init__(self) -> None:
        # day -> helper node id -> requesting device id -> tokens
        self._days: dict[str, dict[str, dict[str, int]]] = {}

    def credit(self, helpers: tuple[str, ...] | list[str], device: str, tokens: int, day: str | None = None) -> None:
        if tokens <= 0 or not helpers:
            return
        day = day or today()
        if day not in self._days:
            self._days[day] = defaultdict(lambda: defaultdict(int))
            for old in sorted(self._days)[:-KEEP_DAYS]:
                del self._days[old]
        for node_id in set(helpers):
            self._days[day][node_id][device] += tokens

    def lent(self, node_id: str, excluding: str = "", day: str | None = None) -> int:
        """Tokens ``node_id`` helped generate on ``day`` (today) for anyone but ``excluding``."""
        by_device = self._days.get(day or today(), {}).get(node_id, {})
        return sum(n for device, n in by_device.items() if not (excluding and device == excluding))
