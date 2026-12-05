"""QA spec 17.4 accounting assertions (unit fixtures, NOT measurements)."""
import concurrent.futures as cf

import pytest

from app.accounting import PriceTable, aggregate_savings, net_savings, summarize_receipts
from app.db import MemoryRepository
from app.provider import MeteredProvider
from tests.conftest import TEST_PRICES, FakeBackend, make_settings


def r(id_, purpose, total, cost=0.0, inp=None):
    return {"id": id_, "purpose": purpose, "total_tokens": total, "input_tokens": inp if inp is not None else total,
            "estimated_cost_usd": cost}


def test_spec_fixture_arithmetic():
    base = [r("b", "generation", 10_000)]
    opt = [r("o1", "generation", 5_000), r("o2", "fact_extraction", 1_000), r("o3", "recall_generation", 500),
           r("o4", "probe", 500)]
    s = summarize_receipts(opt)
    O = s["generation_tokens"] + s["overhead_tokens"]
    assert O == 7_000 and net_savings(summarize_receipts(base)["generation_tokens"], O) == {"net_saved": 3000, "net_savings_pct": 30.0}
    s2 = summarize_receipts(opt + [r("o5", "fallback_generation", 4_000)])
    O2 = s2["generation_tokens"] + s2["overhead_tokens"]
    assert O2 == 11_000 and net_savings(10_000, O2) == {"net_saved": -1000, "net_savings_pct": -10.0}


def test_weighted_aggregate_not_mean_of_percentages():
    agg = aggregate_savings([(1000, 500), (100, 150)])  # +50% and -50%
    assert agg["weighted_pct"] == pytest.approx(100 * (1100 - 650) / 1100, abs=0.01)
    assert agg["negative_cases"] == 1 and agg["median_pct"] == 0.0 and agg["min_pct"] == -50.0


def test_unknown_usage_blocks_aggregate_and_zero_baseline_handled():
    assert aggregate_savings([(1000, 500), (1000, None)])["weighted_pct"] is None
    assert aggregate_savings([(0, 10)])["weighted_pct"] is None
    assert net_savings(0, 0)["net_savings_pct"] is None


def test_no_optimization_case_is_zero_not_positive():
    assert net_savings(800, 800) == {"net_saved": 0, "net_savings_pct": 0.0}


def test_duplicate_receipt_counted_once():
    x = r("same", "generation", 100, 0.01)
    s = summarize_receipts([x, dict(x)])
    assert s["generation_tokens"] == 100 and s["estimated_cost_usd"] == pytest.approx(0.01) and s["calls"] == 1


def test_cached_tokens_are_subset_and_thinking_priced_as_output():
    p = PriceTable({**TEST_PRICES, "models": {"m": {"input_per_1m": 1.0, "output_per_1m": 4.0, "cached_input_per_1m": 0.1}}})
    no_cache = p.generation_cost("m", {"input_tokens": 1000, "output_tokens": 10, "thinking_tokens": 90, "cached_tokens": None})
    cached = p.generation_cost("m", {"input_tokens": 1000, "output_tokens": 10, "thinking_tokens": 90, "cached_tokens": 1000})
    assert no_cache == pytest.approx((1000 * 1.0 + 100 * 4.0) / 1e6)
    assert cached == pytest.approx((1000 * 0.1 + 100 * 4.0) / 1e6) and cached < no_cache


def test_embeddings_metered_separately_from_generation():
    s = summarize_receipts([r("e", "embedding", 300), r("g", "generation", 100)])
    assert s["embedding_tokens"] == 300 and s["generation_tokens"] == 100 and s["overhead_tokens"] == 0


def test_concurrent_settlement_is_exact():
    repo = MemoryRepository()
    p = MeteredProvider(FakeBackend(), repo, PriceTable(TEST_PRICES), make_settings(max_concurrent_provider_calls=8))
    with cf.ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda i: p.generate(system="s", messages=[{"role": "user", "content": f"q{i}"}],
                                                request_id=f"r{i}", arm="a"), range(40)))
    st = repo.budget_get()
    assert st["reserved_usd"] == pytest.approx(0, abs=1e-12)
    assert st["settled_usd"] == pytest.approx(sum(x.receipt["estimated_cost_usd"] for x in res))
    assert st["generation_calls"] == 40


def test_receipt_has_protocol_fields_and_no_content():
    repo = MemoryRepository()
    p = MeteredProvider(FakeBackend(), repo, PriceTable(TEST_PRICES), make_settings())
    res = p.generate(system="SYS-SECRET", messages=[{"role": "user", "content": "PROMPT-SECRET"}], request_id="rq", arm="a")
    rec = res.receipt
    for k in ("run_id", "case_id", "parent_call_id", "price_version", "usage_missing", "raw_usage", "reserved_usd",
              "estimated_cost_usd", "status", "created_at", "purpose", "model"):
        assert k in rec
    assert rec["usage_missing"] is False and rec["price_version"]
    assert "PROMPT-SECRET" not in str(rec) and "SYS-SECRET" not in str(rec)


def test_fallback_receipt_links_parent(monkeypatch):
    from fastapi.testclient import TestClient
    import json, uuid
    from pathlib import Path
    from app.main import build_app_state, create_app
    demo = json.loads((Path(__file__).resolve().parents[3] / "benchmarks" / "fixtures" / "demo.json").read_text())
    be = FakeBackend()
    n = {"i": 0}
    def ans(system, messages, schema):
        n["i"] += 1
        return "You haven't mentioned the budget." if n["i"] == 1 else "75k PKR"
    be.answer_fn = ans
    c = TestClient(create_app(build_app_state(make_settings(), repo=MemoryRepository(), backend=be, prices=PriceTable(TEST_PRICES))))
    sid = c.post("/api/sessions", json={}).json()["session_id"]
    c.post(f"/api/sessions/{sid}/append", json={"session_id": sid, "turns": demo["history"], "request_id": uuid.uuid4().hex})
    out = c.post("/api/chat", json={"session_id": sid, "message": "budget?", "request_id": uuid.uuid4().hex}).json()
    gens = [x for x in out["usage"]["receipts"] if x["purpose"] in ("generation", "fallback_generation")]
    assert gens[1]["parent_call_id"] == gens[0]["id"] and gens[0]["parent_call_id"] is None
