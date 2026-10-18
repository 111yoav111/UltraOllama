"""Lend and borrow: a device whose PC lends compute to the pool earns a bigger daily quota."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest

from ultraollama.common.proxy import GenerationStats
from ultraollama.config import Config, ConfigError
from ultraollama.gate.admin.service import Admin
from ultraollama.gate.state import State
from ultraollama.identities import Identities
from ultraollama.power.hub.ledger import LendingLedger
from ultraollama.power.hub.runtime import ActiveStream, Hub
from ultraollama.power.scheduling.task_pool import TaskPriority

from .test_pool_access import chat, pool  # noqa: F401 - fixture


def test_the_ledger_counts_what_each_helper_lent_and_to_whom():
    ledger = LendingLedger()
    ledger.credit(("a", "b"), "phone", 100)
    ledger.credit(("a",), "laptop", 40)
    ledger.credit(("a", "a"), "", 10)  # a client on the hub itself; one helper counted once
    ledger.credit(("a",), "phone", 0)
    assert ledger.lent("a") == 150 and ledger.lent("b") == 100
    assert ledger.lent("a", excluding="laptop") == 110  # lending to yourself doesn't count
    assert ledger.lent("c") == 0


def test_only_the_last_days_are_kept():
    ledger = LendingLedger()
    for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
        ledger.credit(("a",), "x", 5, day=day)
    assert ledger.lent("a", day="2026-01-01") == 0 and ledger.lent("a", day="2026-01-03") == 5


def test_split_answers_credit_their_helpers():
    hub = Hub(Config())
    stream = ActiveStream("POST", "/api/chat", TaskPriority.NORMAL, device="phone")
    hub.record_generation("big", GenerationStats(prompt_tokens=30, gen_tokens=70), stream)
    assert hub.ledger.lent("a") == 0  # served by Ollama: no helper
    stream.helpers = ("a", "b")
    hub.record_generation("big", GenerationStats(prompt_tokens=30, gen_tokens=70), stream)
    assert hub.ledger.lent("a") == 100 and hub.ledger.lent("b", excluding="phone") == 0


def identities(bonus: float, cap: int = 0) -> tuple[Identities, SimpleNamespace]:
    config = Config()
    config.limits.lend_bonus, config.limits.lend_bonus_max = bonus, cap
    hub = SimpleNamespace(ledger=LendingLedger(), event_listeners=[], control=None, registry=None)
    ids = Identities(Admin(State(), config, None), hub)
    ids.links["laptop"] = "laptop-gpu"
    return ids, hub


def test_the_bonus_is_a_share_of_what_the_device_lent_to_others():
    ids, hub = identities(bonus=0.5)
    hub.ledger.credit(("laptop-gpu",), "phone", 1000)
    hub.ledger.credit(("laptop-gpu",), "laptop", 600)  # its own requests
    assert ids.quota_bonus("laptop") == 500
    assert ids.state.quota_bonus("laptop") == 500  # what the gate asks
    assert ids.quota_bonus("phone") == 0  # lends nothing


def test_off_by_default_and_capped():
    ids, hub = identities(bonus=0.0)
    hub.ledger.credit(("laptop-gpu",), "phone", 1000)
    assert ids.quota_bonus("laptop") == 0
    ids, hub = identities(bonus=2.0, cap=300)
    hub.ledger.credit(("laptop-gpu",), "phone", 1000)
    assert ids.quota_bonus("laptop") == 300


@pytest.mark.parametrize("bonus, cap", [(-1.0, 0), (101.0, 0), (float("nan"), 0), (0.5, -1)])
def test_config_is_checked(bonus, cap):
    config = Config()
    config.limits.lend_bonus, config.limits.lend_bonus_max = bonus, cap
    with pytest.raises(ConfigError, match="lend_bonus"):
        config.validate()


def test_a_used_up_daily_quota_grows_with_what_the_device_lent(pool):  # noqa: F811
    device = pool.device
    pool.call(lambda: pool.state.update_device(device.id, limits=replace(device.limits, tokens_per_day=1)))
    pool.call(lambda: pool.state.add_usage(device.id, requests=1, prompt_tokens=5, completion_tokens=5))

    def ask() -> httpx.Response:
        return httpx.post(pool.gate_url + "/api/chat", headers=pool.headers(), json=chat(stream=False), timeout=10)

    assert ask().status_code == 429
    pool.state.quota_bonus = lambda device_id: 100 if device_id == device.id else 0
    assert ask().status_code == 200
