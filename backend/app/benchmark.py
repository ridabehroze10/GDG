"""Canonical three-arm benchmark over frozen synthetic fixtures (controlled replay, not live chat).

Each case: fresh evaluation session -> store frozen history (no calls) -> full / last-N / optimized arms with the
same model, system instruction, JSON answer schema and output budget -> programmatic scoring against ground truth.
Optimized-arm overhead includes all one-time prep for that case (embeddings + fact extraction), amortised over
exactly one measured request. Stops early, returning partial results, if the budget guard or quota refuses.

CLI:  python -m app.benchmark --cases L01 L02 L03   (writes benchmark_results/<timestamp>.json)
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .accounting import net_savings, summarize_receipts
from .db import now_iso

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"

JSON_INSTRUCTION = "\n\nRespond only with a JSON object matching the required fields."


def load_fixtures() -> dict:
    return json.loads((FIXTURES / "benchmark.json").read_text(encoding="utf-8"))


def load_demo() -> dict:
    return json.loads((FIXTURES / "demo.json").read_text(encoding="utf-8"))


def _norm(v):
    if isinstance(v, str):
        s = unicodedata.normalize("NFKC", v).strip().lower()
        return re.sub(r"[\s.]+", " ", s)
    return v


def score_value(expected, actual) -> bool:
    if expected is None:
        return actual is None or (isinstance(actual, str) and actual.strip().lower() in ("", "null", "none", "unknown"))
    if isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, (int, float)):
        try:
            return actual is not None and not isinstance(actual, bool) and float(actual) == float(expected)
        except (TypeError, ValueError):
            return False
    if isinstance(expected, str):
        if not isinstance(actual, str):
            return False
        e, a = _norm(expected), _norm(actual)
        # Allow common suffixes like 'Express.js' / 'PostgreSQL 16' while requiring the expected token itself.
        return a == e or re.search(rf"(^|[^a-z0-9]){re.escape(e)}([^a-z0-9]|$)", a.replace(".js", " js")) is not None
    return expected == actual


def score_case(case: dict, parsed) -> dict:
    if not isinstance(parsed, dict):
        return {"passed": False, "critical_correct": 0, "critical_total": len(case["critical_keys"]),
                "fields": {}, "reason": "no valid JSON answer"}
    fields = {}
    for k, ev in case["expected"].items():
        fields[k] = {"expected": ev, "actual": parsed.get(k), "correct": score_value(ev, parsed.get(k)),
                     "critical": k in case["critical_keys"]}
    crit = [f for f in fields.values() if f["critical"]]
    ok = sum(1 for f in crit if f["correct"])
    return {"passed": ok == len(crit), "critical_correct": ok, "critical_total": len(crit), "fields": fields}


def retrieval_recall(case: dict, history: list[dict], arm: dict, facts: list[dict]) -> dict | None:
    src_idx = case.get("source_turn_indexes") or []
    if not src_idx:
        return None
    src_ids = [history[i]["id"] for i in src_idx]
    ctx = arm.get("context") or {}
    included = set(ctx.get("recent_ids") or []) | set(ctx.get("retrieved_ids") or [])
    pinned = set(ctx.get("pinned_fact_ids") or [])
    pinned_sources = {f["source_turn_id"] for f in facts if f["id"] in pinned}
    raw_hits = sum(1 for s in src_ids if s in included)
    evidence_hits = sum(1 for s in src_ids if s in included or s in pinned_sources)
    return {"source_turns": len(src_ids), "raw_turn_recall": raw_hits / len(src_ids),
            "evidence_recall": evidence_hits / len(src_ids)}


def run_benchmark(gateway, tenant: str, case_ids: list[str], request_id: str,
                  arms: tuple = ("full", "truncated", "optimized"), keep_sessions: bool = False) -> dict:
    s = gateway.s
    fx = load_fixtures()
    by_id = {c["id"]: c for c in fx["cases"]}
    unknown = [c for c in case_ids if c not in by_id]
    if unknown:
        raise ValueError(f"Unknown case IDs: {unknown}")
    if len(case_ids) > s.max_benchmark_cases:
        raise ValueError(f"At most {s.max_benchmark_cases} cases per run (APP_MAX_BENCHMARK_CASES).")
    started = time.perf_counter()
    results, stopped = [], None
    for cid in case_ids:
        case = by_id[cid]
        sess = gateway.repo.create_session(tenant, "balanced", f"benchmark:{cid}:{request_id}")
        sid = sess["session_id"]
        rows = gateway.vault.append(tenant, sid, [(t["role"], t["content"], {"source": "fixture", "case": cid})
                                                  for t in case["history"]])
        question = case["question"] + JSON_INSTRUCTION
        cmp = gateway.compare_on_history(tenant, sid, rows, question, "balanced", f"{request_id}:{cid}",
                                         json_schema=case["answer_schema"], max_output=s.benchmark_output_tokens,
                                         arms=arms)
        facts = gateway.repo.list_facts(tenant, sid)
        case_res = {"id": cid, "category": case["category"], "language": case["language"], "arms": {},
                    "savings": cmp["savings"], "prep": cmp["prep"]["summary"], "session_id": sid,
                    "prep_warnings": cmp["prep"]["warnings"],
                    "prep_receipts": cmp["prep"]["receipts"],
                    "facts": [{"key": f["key"], "value": f["value"], "status": f["status"], "source_quote": f["source_quote"]}
                              for f in facts]}
        for name, arm in cmp["arms"].items():
            entry = {"answer": arm["answer"], "parsed": arm["parsed"], "error": arm["error"], "usage": arm["usage"],
                     "latency_ms": arm["latency_ms"], "mode_used": arm["mode_used"],
                     "fallback_used": arm["quality"]["fallback_used"], "quality_status": arm["quality"]["status"],
                     "attempts": arm["quality"]["attempts"], "warnings": arm["warnings"],
                     "context": {k: arm["context"].get(k) for k in ("recent_ids", "retrieved_ids", "pinned_fact_ids",
                                                                    "paged_out_ids", "retrieval_mode", "bypassed",
                                                                    "assembled_input_estimate")},
                     "receipts": arm["receipts"]}
            entry["score"] = score_case(case, arm["parsed"]) if not arm["error"] else None
            entry["retrieval"] = retrieval_recall(case, rows, arm, facts) if name == "optimized" else None
            case_res["arms"][name] = entry
            if arm["error"] and arm["error"]["code"] in ("budget_rejected", "rate_limited", "live_disabled"):
                stopped = f"{arm['error']['code']}: {arm['error']['message']}"
        results.append(case_res)
        if not keep_sessions:
            gateway.repo.delete_session(tenant, sid)
            gateway.clear_caches(tenant, sid)
        if stopped:
            break
    return {"request_id": request_id, "created_at": now_iso(), "model": s.gemini_model, "embed_model": s.gemini_embed_model,
            "location": s.location, "max_output_tokens": s.benchmark_output_tokens, "cases_requested": case_ids,
            "cases_completed": len(results), "stopped_early": stopped, "results": results,
            "report": report(results), "wall_clock_ms": int((time.perf_counter() - started) * 1000),
            "note": "Controlled replay of frozen synthetic histories. Small curated set; does not prove universal quality parity."}


def report(results: list[dict]) -> dict:
    arms = ["full", "truncated", "optimized"]
    rep: dict = {"per_arm": {}}
    for a in arms:
        entries = [r["arms"][a] for r in results if a in r["arms"]]
        if not entries:
            continue
        scored = [e for e in entries if e["score"] is not None]
        crit_c = sum(e["score"]["critical_correct"] for e in scored)
        crit_t = sum(e["score"]["critical_total"] for e in scored)
        receipts = [rc for e in entries for rc in e["receipts"]]
        summ = summarize_receipts(receipts)
        rep["per_arm"][a] = {
            "cases": len(entries), "errors": sum(1 for e in entries if e["error"]),
            "task_pass": sum(1 for e in scored if e["score"]["passed"]),
            "critical_correct": crit_c, "critical_total": crit_t,
            "generation_tokens": summ["generation_tokens"], "overhead_tokens": summ["overhead_tokens"],
            "embedding_tokens": summ["embedding_tokens"], "unknown_usage_calls": summ["unknown_usage_calls"],
            "input_tokens": sum((e["usage"].get("input_tokens") or 0) for e in entries),
            "estimated_cost_usd": round(summ["estimated_cost_usd"], 6),
            "mean_latency_ms": round(sum(e["latency_ms"] or 0 for e in entries) / len(entries)),
            "fallbacks": sum(1 for e in entries if e["fallback_used"]),
        }
    # Net savings across the workload, including all prep overhead (amortised over the actual measured requests).
    full_ok = [r for r in results if "full" in r["arms"] and "optimized" in r["arms"]
               and not r["arms"]["full"]["error"] and not r["arms"]["optimized"]["error"]]
    if full_ok:
        B = sum(summarize_receipts(r["arms"]["full"]["receipts"])["generation_tokens"] for r in full_ok)
        opt = [summarize_receipts(r["arms"]["optimized"]["receipts"]) for r in full_ok]
        prep = [r["prep"] for r in full_ok]
        O_req = sum(o["generation_tokens"] + o["overhead_tokens"] for o in opt)
        O_all = O_req + sum(p["overhead_tokens"] for p in prep)
        unknown = sum(o["unknown_usage_calls"] for o in opt) + sum(p["unknown_usage_calls"] for p in prep)
        fin = sum(r["arms"]["full"]["usage"].get("input_tokens") or 0 for r in full_ok)
        oin = sum(r["arms"]["optimized"]["usage"].get("input_tokens") or 0 for r in full_ok)
        rec = [r["arms"]["optimized"]["retrieval"] for r in full_ok if r["arms"]["optimized"].get("retrieval")]
        rep["workload"] = {
            "comparable_cases": len(full_ok),
            "baseline_generation_tokens_B": B,
            "optimized_tokens_O_including_prep": O_all,
            "optimized_tokens_excluding_prep": O_req,
            "gross_input_reduction": net_savings(fin, oin),
            "net_savings_including_prep": net_savings(B, O_all) if not unknown else {"net_saved": None, "net_savings_pct": None},
            "net_savings_excluding_prep": net_savings(B, O_req) if not unknown else {"net_saved": None, "net_savings_pct": None},
            "embedding_tokens_prep_and_query": sum(p["embedding_tokens"] for p in prep) + sum(o["embedding_tokens"] for o in opt),
            "mean_raw_turn_recall": round(sum(x["raw_turn_recall"] for x in rec) / len(rec), 3) if rec else None,
            "mean_evidence_recall": round(sum(x["evidence_recall"] for x in rec) / len(rec), 3) if rec else None,
            "unknown_usage_calls": unknown,
        }
        all_receipts = [rc for r in results for e in r["arms"].values() for rc in e["receipts"]]
        prep_cost = sum(r["prep"]["estimated_cost_usd"] for r in results)
        rep["actual_experiment_spend_usd"] = round(summarize_receipts(all_receipts)["estimated_cost_usd"] + prep_cost, 6)
    return rep


if __name__ == "__main__":  # pragma: no cover - live CLI
    import argparse
    import uuid

    from .main import build_app_state

    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="+", default=None)
    ap.add_argument("--tenant", default="benchmark")
    ap.add_argument("--keep-sessions", action="store_true")
    args = ap.parse_args()
    state = build_app_state()
    ids = args.cases or load_fixtures()["default_cases"]
    out = run_benchmark(state.gateway, args.tenant, ids, f"cli-{uuid.uuid4().hex[:12]}", keep_sessions=args.keep_sessions)
    dest = Path(__file__).resolve().parents[1] / "benchmark_results"
    dest.mkdir(exist_ok=True)
    path = dest / f"benchmark_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out["report"], indent=1, ensure_ascii=False))
    print("stopped_early:", out["stopped_early"], "| written:", path)
