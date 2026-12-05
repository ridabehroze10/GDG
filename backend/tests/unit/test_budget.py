import pytest

from app.db import BudgetRejected, MemoryRepository
from app.provider import MeteredProvider, ProviderError
from app.accounting import PriceTable
from tests.conftest import TEST_PRICES, FakeBackend, make_settings


def test_reserve_rejects_over_cap_and_call_limits():
    r = MemoryRepository()
    r.budget_reserve(1.0, "generation", 2.0, 2, 1)
    with pytest.raises(BudgetRejected):
        r.budget_reserve(1.5, "generation", 2.0, 2, 1)  # cap
    r.budget_reserve(0.1, "generation", 2.0, 2, 1)
    with pytest.raises(BudgetRejected):
        r.budget_reserve(0.01, "generation", 2.0, 2, 1)  # call limit
    r.budget_reserve(0.01, "embedding", 2.0, 2, 1)
    with pytest.raises(BudgetRejected):
        r.budget_reserve(0.01, "embedding", 2.0, 2, 1)


def test_settle_with_actual_and_unknown_keeps_reservation():
    r = MemoryRepository()
    r.budget_reserve(0.5, "generation", 5, 10, 10)
    st = r.budget_settle(0.5, 0.1)
    assert st["reserved_usd"] == 0 and st["settled_usd"] == pytest.approx(0.1)
    r.budget_reserve(0.5, "generation", 5, 10, 10)
    st = r.budget_settle(0.5, None)
    assert st["settled_usd"] == pytest.approx(0.6) and st["unreconciled_usd"] == pytest.approx(0.5)


def test_kill_switch_blocks_calls_before_provider():
    r, b = MemoryRepository(), FakeBackend()
    p = MeteredProvider(b, r, PriceTable(TEST_PRICES), make_settings())
    r.budget_set_enabled(False)
    with pytest.raises(ProviderError) as e:
        p.generate(system="s", messages=[{"role": "user", "content": "hi"}], request_id="r", arm="a")
    assert e.value.kind == "budget_rejected" and b.gen_calls == []


def test_live_disabled_without_price_or_flag():
    r, b = MemoryRepository(), FakeBackend()
    assert not MeteredProvider(b, r, PriceTable(None), make_settings()).live_status()[0]
    assert not MeteredProvider(b, r, PriceTable(TEST_PRICES), make_settings(live_enabled=False)).live_status()[0]


def test_failed_call_emits_receipt_and_keeps_conservative_spend():
    r, b = MemoryRepository(), FakeBackend()
    b.fail_generate = TimeoutError("deadline")
    p = MeteredProvider(b, r, PriceTable(TEST_PRICES), make_settings())
    with pytest.raises(ProviderError) as e:
        p.generate(system="s", messages=[{"role": "user", "content": "hi"}], request_id="r", arm="a")
    assert e.value.receipt["status"] == "error" and e.value.receipt["total_tokens"] is None
    assert e.value.kind == "timeout"
    assert r.budget_get()["unreconciled_usd"] > 0


def test_receipt_uses_reported_usage():
    r, b = MemoryRepository(), FakeBackend()
    p = MeteredProvider(b, r, PriceTable(TEST_PRICES), make_settings())
    res = p.generate(system="sys", messages=[{"role": "user", "content": "hello there"}], request_id="r", arm="a")
    assert res.receipt["total_tokens"] == res.usage["total_tokens"]
    assert res.receipt["estimated_cost_usd"] is not None
    st = r.budget_get()
    assert st["reserved_usd"] == 0 and st["generation_calls"] == 1
