import pytest

from app.accounting import PriceTable, PricingError, net_savings, summarize_receipts
from tests.conftest import TEST_PRICES


def test_cost_does_not_double_count_cached_tokens():
    p = PriceTable({**TEST_PRICES, "models": {"m": {"input_per_1m": 1.0, "output_per_1m": 4.0, "cached_input_per_1m": 0.25}}})
    c = p.generation_cost("m", {"input_tokens": 1000, "cached_tokens": 400, "output_tokens": 100, "thinking_tokens": 50})
    assert c == pytest.approx((600 * 1.0 + 400 * 0.25 + 150 * 4.0) / 1e6)


def test_missing_price_disables_and_never_assumes_zero():
    p = PriceTable({**TEST_PRICES})
    assert p.generation_cost("unknown", {"input_tokens": 1, "output_tokens": 1}) is None
    with pytest.raises(PricingError):
        p.require("unknown")
    with pytest.raises(PricingError):
        PriceTable(None).require("fake-gen")


def test_missing_usage_is_unknown_not_zero():
    s = summarize_receipts([{"purpose": "generation", "total_tokens": None, "estimated_cost_usd": None},
                            {"purpose": "generation", "total_tokens": 100, "estimated_cost_usd": 0.001},
                            {"purpose": "fact_extraction", "total_tokens": 30, "estimated_cost_usd": 0.0001},
                            {"purpose": "embedding", "input_tokens": None, "estimated_cost_usd": None}])
    assert s["generation_tokens"] == 100 and s["overhead_tokens"] == 30
    assert s["unknown_usage_calls"] == 2 and s["cost_unknown_calls"] == 2


def test_net_savings_can_be_negative_and_unavailable():
    assert net_savings(1000, 1200) == {"net_saved": -200, "net_savings_pct": -20.0}
    assert net_savings(None, 10)["net_savings_pct"] is None
    assert net_savings(0, 10)["net_savings_pct"] is None
