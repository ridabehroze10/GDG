"""Benchmark harness plumbing with a mocked provider (no network). Numbers here are NOT measurements."""
import json

from app.accounting import PriceTable
from app.benchmark import load_fixtures, report, run_benchmark, write_artifacts
from app.db import MemoryRepository
from app.main import build_app_state
from tests.conftest import TEST_PRICES, FakeBackend, make_settings, simple_facts


def _state():
    be = FakeBackend()
    be.facts_fn = simple_facts
    fx = {c["id"]: c for c in load_fixtures()["cases"]}
    fx.update({f"{w['id']}.q{i+1}": {"expected": q["expected"]} for w in load_fixtures()["warm_workloads"]
               for i, q in enumerate(w["questions"])})
    def ans(system, messages, schema):  # echoes nothing useful: produces schema-shaped nulls
        props = (schema or {}).get("properties", {})
        return json.dumps({k: None for k in props})
    be.answer_fn = ans
    st = build_app_state(make_settings(), repo=MemoryRepository(), backend=be, prices=PriceTable(TEST_PRICES))
    return st, be


def test_benchmark_runs_cold_and_warm_and_writes_artifacts(tmp_path):
    st, be = _state()
    out = run_benchmark(st.gateway, "bench", ["L01", "E01"], "req-bench-1", warm_ids=["W01"])
    assert out["cases_completed"] == 2 + 4 and out["stopped_early"] is None
    assert out["git"]["commit"] and set(out["fixtures_sha256"]) == {"benchmark.json", "demo.json"}
    rep = out["report"]
    for k in ("cold_start_including_all_prep", "warm_session_including_all_prep", "short_history_bypass"):
        assert k in rep["savings"]
    assert rep["per_arm"]["optimized"]["task_pass_first_attempt"] <= rep["per_arm"]["optimized"]["cases"]
    # warm workload: one-time prep only on the first question
    warm = [r for r in out["results"] if r["kind"] == "warm_session"]
    assert warm[0]["prep"]["overhead_tokens"] > 0 and all(r["prep"]["overhead_tokens"] == 0 for r in warm[1:])
    # receipts carry run/case ids
    rc = warm[1]["arms"]["full"]["receipts"][0]
    assert rc["run_id"] == "req-bench-1" and rc["case_id"] == "W01.q2"
    d = write_artifacts(out, tmp_path)
    assert (d / "case_results.json").exists() and (d / "case_results.csv").read_text().count("\n") > 6
    assert all(json.loads(l)["case_id"] for l in (d / "usage_receipts.jsonl").read_text().splitlines())
    assert st.repo.list_sessions("bench") == []  # evaluation sessions deleted


def test_report_unknown_usage_makes_aggregate_unavailable():
    st, be = _state()
    out = run_benchmark(st.gateway, "bench", ["L01"], "req-bench-2")
    r = out["results"][0]
    r["prep_receipts"][-1]["total_tokens"] = None
    r["prep_receipts"][-1]["input_tokens"] = None
    r["prep_receipts"][-1]["status"] = "unknown_usage"
    rep = report(out["results"])
    assert rep["savings"]["cold_start_including_all_prep"]["weighted_pct"] is None
