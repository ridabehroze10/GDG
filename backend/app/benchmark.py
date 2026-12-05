"""Canonical three-arm benchmark over frozen synthetic fixtures (controlled replay, not live chat).

Cold-start cases: fresh evaluation session per case -> frozen history stored (no calls) -> full / last-N / optimized
arms with the same model, system instruction, JSON answer schema and output budget -> deterministic scoring.
The optimized arm is charged ALL one-time prep for its case (embeddings + fact extraction), amortised over exactly
one measured request.

Warm workloads: several questions on ONE frozen history; prep is charged once and amortised only over the
questions actually run.

Stops early with partial results if the budget guard or quota refuses. Never raises caps.

CLI:  python -m app.benchmark --cases L01 L02 [--warm W01] [--out ../benchmarks/results]
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import statistics
import subprocess
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from .accounting import aggregate_savings, summarize_receipts
from .db import now_iso
from .provider import CALL_CONTEXT

# Frozen fixtures live at <repo>/benchmarks/fixtures; the container copies them to /app/benchmarks/fixtures.
FIXTURES = Path(os.getenv("FIXTURES_DIR") or (Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures"))
JSON_INSTRUCTION = "\n\nRespond only with a JSON object matching the required fields."
STOP_CODES = ("budget_rejected", "rate_limited", "live_disabled", "budget_store_unavailable")


def load_fixtures() -> dict:
    return json.loads((FIXTURES / "benchmark.json").read_text(encoding="utf-8"))


def load_demo() -> dict:
    return json.loads((FIXTURES / "demo.json").read_text(encoding="utf-8"))


def fixture_hashes() -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(FIXTURES.glob("*.json"))}


def git_state() -> dict:
    root = Path(__file__).resolve().parents[2]
    try:
        commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()  # nosec B603 B607
        dirty = bool(subprocess.check_output(["git", "-C", str(root), "status", "--porcelain", "--", "backend/app",  # nosec B603 B607
                                              "benchmarks/fixtures", "backend/pricing.json"], text=True).strip())
        return {"commit": commit, "dirty": dirty}
    except Exception:
        return {"commit": os.getenv("GIT_COMMIT", "unknown"), "dirty": None}


# ------------------------------------------------------------------ scoring
def _norm(v):
    if isinstance(v, str):
        s = unicodedata.normalize("NFKC", v).strip().lower()
        return re.sub(r"[\s.]+", " ", s).strip()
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
        return a == e or re.search(rf"(^|[^a-z0-9]){re.escape(e)}([^a-z0-9]|$)", a.replace(".js", " js")) is not None
    return expected == actual


def score_case(expected: dict, critical_keys: list[str], parsed) -> dict:
    if not isinstance(parsed, dict):
        return {"passed": False, "critical_correct": 0, "critical_total": len(critical_keys), "fields": {},
                "reason": "no valid JSON answer"}
    fields = {k: {"expected": ev, "actual": parsed.get(k), "correct": score_value(ev, parsed.get(k)),
                  "critical": k in critical_keys} for k, ev in expected.items()}
    crit = [f for f in fields.values() if f["critical"]]
    ok = sum(1 for f in crit if f["correct"])
    return {"passed": ok == len(crit), "critical_correct": ok, "critical_total": len(crit), "fields": fields}


def retrieval_recall(src_idx: list[int], history: list[dict], ctx: dict, facts: list[dict]) -> dict | None:
    if not src_idx:
        return None
    src_ids = [history[i]["id"] for i in src_idx]
    included = set(ctx.get("recent_ids") or []) | set(ctx.get("retrieved_ids") or [])
    pinned = set(ctx.get("pinned_fact_ids") or [])
    pinned_sources = {f["source_turn_id"] for f in facts if f["id"] in pinned}
    raw = sum(1 for s in src_ids if s in included)
    ev = sum(1 for s in src_ids if s in included or s in pinned_sources)
    return {"source_turns": len(src_ids), "raw_turn_recall": raw / len(src_ids), "evidence_recall": ev / len(src_ids)}


def _arm_entry(name: str, arm: dict, expected: dict, critical: list[str]) -> dict:
    gens = [a for a in arm["quality"]["attempts"] if a.get("stage") == "generation"]
    entry = {"answer": arm["answer"], "parsed": arm["parsed"], "error": arm["error"], "usage": arm["usage"],
             "latency_ms": arm["latency_ms"], "mode_used": arm["mode_used"], "fallback_used": arm["quality"]["fallback_used"],
             "quality_status": arm["quality"]["status"], "warnings": arm["warnings"], "attempts": arm["quality"]["attempts"],
             "context": {k: arm["context"].get(k) for k in ("recent_ids", "retrieved_ids", "pinned_fact_ids", "paged_out_ids",
                                                            "retrieval_mode", "bypassed", "assembled_input_estimate")},
             "receipts": arm["receipts"], "generation_attempts": max(1, len(gens)) if name == "optimized" else 1}
    entry["score"] = score_case(expected, critical, arm["parsed"]) if not arm["error"] else None
    if name == "optimized" and gens and not arm["error"]:
        entry["first_pass_score"] = score_case(expected, critical, gens[0].get("parsed"))
    else:
        entry["first_pass_score"] = entry["score"]
    return entry


def _stop_reason(arms: dict) -> str | None:
    for a in arms.values():
        if a["error"] and a["error"]["code"] in STOP_CODES:
            return f"{a['error']['code']}: {a['error']['message']}"
    return None


# ------------------------------------------------------------------ runners
def run_case(gateway, tenant: str, case: dict, request_id: str, arms: tuple, keep: bool) -> dict:
    s = gateway.s
    cid = case["id"]
    token = CALL_CONTEXT.set({"run_id": request_id, "case_id": cid})
    try:
        sess = gateway.repo.create_session(tenant, "balanced", f"benchmark:{cid}:{request_id}")
        sid = sess["session_id"]
        rows = gateway.vault.append(tenant, sid, [(t["role"], t["content"], {"source": "fixture", "case": cid})
                                                  for t in case["history"]]) if case["history"] else []
        cmp = gateway.compare_on_history(tenant, sid, rows, case["question"] + JSON_INSTRUCTION, "balanced",
                                         f"{request_id}:{cid}", json_schema=case["answer_schema"],
                                         max_output=s.benchmark_output_tokens, arms=arms)
        facts = gateway.repo.list_facts(tenant, sid)
        res = {"id": cid, "kind": "cold_start", "category": case["category"], "language": case["language"],
               "history_turns": len(rows), "arms": {}, "savings": cmp["savings"], "prep": cmp["prep"]["summary"],
               "prep_receipts": cmp["prep"]["receipts"], "prep_warnings": cmp["prep"]["warnings"],
               "facts": [{"key": f["key"], "value": f["value"], "status": f["status"], "source_quote": f["source_quote"]}
                         for f in facts]}
        for name, arm in cmp["arms"].items():
            e = _arm_entry(name, arm, case["expected"], case["critical_keys"])
            if name == "optimized":
                e["retrieval"] = retrieval_recall(case.get("source_turn_indexes") or [], rows, arm["context"], facts)
            res["arms"][name] = e
        res["stopped"] = _stop_reason(cmp["arms"])
        if not keep:
            gateway.repo.delete_session(tenant, sid)
            gateway.clear_caches(tenant, sid)
        return res
    finally:
        CALL_CONTEXT.reset(token)


def run_warm(gateway, tenant: str, wl: dict, request_id: str, arms: tuple, keep: bool) -> list[dict]:
    s = gateway.s
    hist = load_demo()["history"] if wl.get("history_from") == "demo" else wl["history"]
    sess = gateway.repo.create_session(tenant, "balanced", f"benchmark:{wl['id']}:{request_id}")
    sid = sess["session_id"]
    rows = gateway.vault.append(tenant, sid, [(t["role"], t["content"], {"source": "fixture", "case": wl["id"]}) for t in hist])
    out = []
    for i, q in enumerate(wl["questions"]):
        cid = f"{wl['id']}.q{i + 1}"
        token = CALL_CONTEXT.set({"run_id": request_id, "case_id": cid})
        try:
            cmp = gateway.compare_on_history(tenant, sid, rows, q["q"] + JSON_INSTRUCTION, "balanced", f"{request_id}:{cid}",
                                             json_schema=q["schema"], max_output=s.benchmark_output_tokens, arms=arms)
        finally:
            CALL_CONTEXT.reset(token)
        facts = gateway.repo.list_facts(tenant, sid)
        res = {"id": cid, "kind": "warm_session", "workload": wl["id"], "category": "warm_session",
               "language": wl["language"], "history_turns": len(rows), "arms": {}, "savings": cmp["savings"],
               "prep": cmp["prep"]["summary"], "prep_receipts": cmp["prep"]["receipts"], "prep_warnings": cmp["prep"]["warnings"],
               "facts": [{"key": f["key"], "value": f["value"], "status": f["status"]} for f in facts]}
        for name, arm in cmp["arms"].items():
            res["arms"][name] = _arm_entry(name, arm, q["expected"], q["critical_keys"])
        res["stopped"] = _stop_reason(cmp["arms"])
        out.append(res)
        if res["stopped"]:
            break
    if not keep:
        gateway.repo.delete_session(tenant, sid)
        gateway.clear_caches(tenant, sid)
    return out


def run_benchmark(gateway, tenant: str, case_ids: list[str], request_id: str,
                  arms: tuple = ("full", "truncated", "optimized"), keep_sessions: bool = False,
                  warm_ids: list[str] | None = None) -> dict:
    s = gateway.s
    fx = load_fixtures()
    by_id = {c["id"]: c for c in fx["cases"]}
    warm = {w["id"]: w for w in fx.get("warm_workloads", [])}
    unknown = [c for c in case_ids if c not in by_id] + [w for w in (warm_ids or []) if w not in warm]
    if unknown:
        raise ValueError(f"Unknown case IDs: {unknown}")
    if len(case_ids) > s.max_benchmark_cases:
        raise ValueError(f"At most {s.max_benchmark_cases} cases per run (APP_MAX_BENCHMARK_CASES).")
    started = time.perf_counter()
    budget_before = gateway.repo.budget_get()
    results: list[dict] = []
    stopped = None
    for cid in case_ids:
        r = run_case(gateway, tenant, by_id[cid], request_id, arms, keep_sessions)
        results.append(r)
        if r["stopped"]:
            stopped = r["stopped"]
            break
    for wid in (warm_ids or []):
        if stopped:
            break
        rs = run_warm(gateway, tenant, warm[wid], request_id, arms, keep_sessions)
        results += rs
        stopped = next((r["stopped"] for r in rs if r["stopped"]), None)
    heldout = set(fx.get("heldout_cases", []))
    return {
        "request_id": request_id, "created_at": now_iso(), "git": git_state(), "fixtures_sha256": fixture_hashes(),
        "model": s.gemini_model, "embed_model": s.gemini_embed_model, "location": s.location,
        "settings": {"thinking_level": s.thinking_level, "thinking_budget": s.thinking_budget, "temperature": 0.0,
                     "max_output_tokens_benchmark": s.benchmark_output_tokens, "recent_messages_balanced": 6,
                     "embed_batch_size": s.embed_batch_size, "bypass_history_tokens": s.bypass_history_tokens},
        "router_policy": _router_policy(), "price_version": gateway.prices.version,
        "token_counting": "provider usage_metadata (measured); local heuristic only for prompt-size estimates",
        "cases_requested": case_ids, "warm_requested": warm_ids or [], "cases_completed": len(results),
        "heldout_cases_in_run": sorted(heldout & {r["id"] for r in results}),
        "stopped_early": stopped, "results": results, "report": report(results, heldout),
        "budget_before": budget_before, "budget_after": gateway.repo.budget_get(),
        "wall_clock_ms": int((time.perf_counter() - started) * 1000),
        "note": "Controlled replay of frozen synthetic histories. Small curated set; descriptive evidence only.",
    }


def _router_policy() -> dict:
    from . import gateway as g
    return {"weak_cosine": g.WEAK_COSINE, "cosine_margin": g.COSINE_MARGIN, "weak_lexical": g.WEAK_LEXICAL,
            "referential_extra_k": g.REFERENTIAL_EXTRA_K, "max_generations_per_request": g.MAX_GENERATIONS_PER_REQUEST,
            "calibrated_on": "2026-12-05 scores of the 10 default cases (NOT held-out)"}


# ------------------------------------------------------------------ reporting
def _gen_total(receipts):
    s = summarize_receipts(receipts)
    return None if s["unknown_usage_calls"] else s["generation_tokens"] + s["overhead_tokens"]


def _pairs(rs, include_prep: bool):
    out = []
    for r in rs:
        B = _gen_total(r["arms"]["full"]["receipts"])
        O = _gen_total(r["arms"]["optimized"]["receipts"])
        if include_prep and O is not None:
            p = summarize_receipts(r["prep_receipts"])
            O = None if p["unknown_usage_calls"] else O + p["overhead_tokens"]
        out.append((B, O))
    return out


def _gross(rs):
    return aggregate_savings([(r["arms"]["full"]["usage"].get("input_tokens"), r["arms"]["optimized"]["usage"].get("input_tokens"))
                              for r in rs])


def _known_only(pairs):
    known = [p for p in pairs if p[0] is not None and p[1] is not None]
    agg = aggregate_savings(known)
    agg["excluded_unknown_cases"] = len(pairs) - len(known)
    agg["label"] = "KNOWN-USAGE CASES ONLY (biased toward success; not the headline figure)"
    return agg


def report(results: list[dict], heldout: set | None = None) -> dict:
    heldout = heldout or set()
    rep: dict = {"per_arm": {}}
    for a in ("full", "truncated", "optimized"):
        entries = [r["arms"][a] for r in results if a in r["arms"]]
        if not entries:
            continue
        scored = [e for e in entries if e["score"] is not None]
        summ = summarize_receipts([rc for e in entries for rc in e["receipts"]])
        lat = [e["latency_ms"] for e in entries if e["latency_ms"] is not None]
        final = sum(1 for e in scored if e["score"]["passed"])
        rep["per_arm"][a] = {
            "cases": len(entries), "errors": sum(1 for e in entries if e["error"]),
            "task_pass": final, "task_pass_final": final,
            "task_pass_first_attempt": sum(1 for e in entries if e.get("first_pass_score") and e["first_pass_score"]["passed"]),
            "critical_correct": sum(e["score"]["critical_correct"] for e in scored),
            "critical_total": sum(e["score"]["critical_total"] for e in scored),
            "input_tokens": sum((e["usage"].get("input_tokens") or 0) for e in entries),
            "generation_tokens": summ["generation_tokens"], "overhead_tokens_in_arm": summ["overhead_tokens"],
            "embedding_tokens_in_arm": summ["embedding_tokens"], "unknown_usage_calls": summ["unknown_usage_calls"],
            "estimated_cost_usd": round(summ["estimated_cost_usd"], 6),
            "mean_latency_ms": round(statistics.mean(lat)) if lat else None,
            "median_latency_ms": round(statistics.median(lat)) if lat else None,
            "fallbacks": sum(1 for e in entries if e["fallback_used"]),
            "generation_attempts": sum(e.get("generation_attempts", 1) for e in entries),
        }
    comparable = [r for r in results if {"full", "optimized"} <= set(r["arms"])
                  and not r["arms"]["full"]["error"] and not r["arms"]["optimized"]["error"]]
    cold = [r for r in comparable if r["kind"] == "cold_start" and r["category"] != "bypass"]
    short = [r for r in comparable if r["kind"] == "cold_start" and r["category"] == "bypass"]
    warm = [r for r in comparable if r["kind"] == "warm_session"]
    rep["savings"] = {
        "definition": "B = full-arm generation total tokens (input+output+thinking); O = optimized generation + fallback "
                      "+ in-arm overhead (+ one-time prep extraction when 'including'). Weighted (sum B - sum O)/sum B. "
                      "Embedding tokens reported separately (different model and price).",
        "cold_start_including_all_prep": aggregate_savings(_pairs(cold, True)),
        "cold_start_including_all_prep_known_only": _known_only(_pairs(cold, True)),
        "cold_start_excluding_prep": aggregate_savings(_pairs(cold, False)),
        "cold_start_gross_input_reduction": _gross(cold),
        "warm_session_including_all_prep": aggregate_savings(_pairs(warm, True)),
        "warm_session_excluding_prep": aggregate_savings(_pairs(warm, False)),
        "warm_session_gross_input_reduction": _gross(warm),
        "short_history_bypass": aggregate_savings(_pairs(short, True)),
        "excluded_cases_with_arm_errors": [r["id"] for r in results if r not in comparable],
        "embedding_tokens_total": sum(summarize_receipts(r["prep_receipts"])["embedding_tokens"] +
                                      (r["arms"]["optimized"]["usage"].get("embedding_tokens") or 0) for r in comparable),
    }
    cost = {}
    for label, rs in (("cold_start", cold), ("warm_session", warm)):
        fb = sum(r["arms"]["full"]["usage"].get("estimated_cost_usd") or 0 for r in rs)
        oc = sum((r["arms"]["optimized"]["usage"].get("estimated_cost_usd") or 0) +
                 summarize_receipts(r["prep_receipts"])["estimated_cost_usd"] for r in rs)
        cost[label] = {"full_usd": round(fb, 6), "optimized_incl_prep_and_embeddings_usd": round(oc, 6),
                       "net_usd_saved": round(fb - oc, 6), "net_pct": round(100 * (fb - oc) / fb, 2) if fb else None}
    rep["cost"] = cost
    regressions = [r["id"] for r in comparable if r["arms"]["full"]["score"] and r["arms"]["full"]["score"]["passed"]
                   and r["arms"]["optimized"]["score"] and not r["arms"]["optimized"]["score"]["passed"]]
    disagreements = [r["id"] for r in comparable if r["arms"]["full"]["parsed"] != r["arms"]["optimized"]["parsed"]]
    crit_fail = [{"id": r["id"], "fields": {k: v for k, v in r["arms"]["optimized"]["score"]["fields"].items()
                                            if v["critical"] and not v["correct"]}}
                 for r in results if "optimized" in r["arms"] and r["arms"]["optimized"]["score"]
                 and r["arms"]["optimized"]["score"]["critical_correct"] < r["arms"]["optimized"]["score"]["critical_total"]]
    rec = [r["arms"]["optimized"].get("retrieval") for r in results if r["arms"].get("optimized", {}).get("retrieval")]
    opt = rep["per_arm"].get("optimized", {})
    rep["quality"] = {
        "regressions_full_pass_optimized_fail": regressions, "answer_disagreements_full_vs_optimized": disagreements,
        "optimized_critical_failures": crit_fail,
        "mean_raw_turn_recall": round(statistics.mean(x["raw_turn_recall"] for x in rec), 3) if rec else None,
        "mean_evidence_recall": round(statistics.mean(x["evidence_recall"] for x in rec), 3) if rec else None,
        "fallback_rate_optimized": round(opt.get("fallbacks", 0) / opt["cases"], 3) if opt.get("cases") else None,
        "prep_warnings": {r["id"]: r["prep_warnings"] for r in results if r["prep_warnings"]},
    }
    by: dict = {}
    for key in ("language", "category"):
        groups: dict = {}
        for r in results:
            g = groups.setdefault(r[key], {"cases": 0})
            g["cases"] += 1
            for a, e in r["arms"].items():
                if e["score"]:
                    g[f"{a}_pass"] = g.get(f"{a}_pass", 0) + int(e["score"]["passed"])
        by[key] = groups
    rep["breakdown"] = by
    ho = [r for r in results if r["id"] in heldout]
    rep["heldout"] = {"ids": [r["id"] for r in ho],
                      "optimized_pass": sum(1 for r in ho if (r["arms"].get("optimized", {}).get("score") or {}).get("passed")),
                      "full_pass": sum(1 for r in ho if (r["arms"].get("full", {}).get("score") or {}).get("passed"))}
    all_receipts = [rc for r in results for e in r["arms"].values() for rc in e["receipts"]] + \
                   [rc for r in results for rc in r["prep_receipts"]]
    tot = summarize_receipts(all_receipts)
    rep["experiment_spend"] = {"estimated_usd_from_receipts": round(tot["estimated_cost_usd"], 6), "calls": tot["calls"],
                               "unknown_usage_calls": tot["unknown_usage_calls"],
                               "note": "estimate from receipts x verified price table; not an invoice"}
    # legacy keys used by the Quality Lab UI
    rep["actual_experiment_spend_usd"] = rep["experiment_spend"]["estimated_usd_from_receipts"]
    pct = lambda a: {"net_savings_pct": a.get("weighted_pct")}  # noqa: E731
    rep["workload"] = {"gross_input_reduction": pct(rep["savings"]["cold_start_gross_input_reduction"]),
                       "net_savings_including_prep": pct(rep["savings"]["cold_start_including_all_prep"]),
                       "net_savings_excluding_prep": pct(rep["savings"]["cold_start_excluding_prep"]),
                       "baseline_generation_tokens_B": rep["savings"]["cold_start_including_all_prep"].get("sum_baseline"),
                       "optimized_tokens_O_including_prep": rep["savings"]["cold_start_including_all_prep"].get("sum_optimized"),
                       "mean_evidence_recall": rep["quality"]["mean_evidence_recall"],
                       "mean_raw_turn_recall": rep["quality"]["mean_raw_turn_recall"]}
    return rep


# ------------------------------------------------------------------ artifacts
def write_artifacts(out: dict, dest: Path) -> Path:
    run_dir = dest / f"run_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "case_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(run_dir / "usage_receipts.jsonl", "w", encoding="utf-8") as f:
        for r in out["results"]:
            for rc in r["prep_receipts"]:
                f.write(json.dumps({**rc, "case_id": rc.get("case_id") or r["id"]}, ensure_ascii=False) + "\n")
            for e in r["arms"].values():
                for rc in e["receipts"]:
                    f.write(json.dumps({**rc, "case_id": rc.get("case_id") or r["id"]}, ensure_ascii=False) + "\n")
    with open(run_dir / "case_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case", "kind", "category", "language", "arm", "pass_final", "pass_first_attempt", "critical_correct",
                    "critical_total", "input_tokens", "generation_tokens", "overhead_tokens", "prep_overhead_tokens",
                    "embedding_tokens", "cost_usd", "latency_ms", "fallback", "mode_used", "raw_turn_recall",
                    "evidence_recall", "error", "failed_fields"])
        for r in out["results"]:
            prep = r["prep"] or {}
            for a, e in r["arms"].items():
                sc, fp = e["score"], e.get("first_pass_score")
                fails = {k: v for k, v in (sc or {}).get("fields", {}).items() if not v["correct"]}
                u = e["usage"]
                w.writerow([r["id"], r["kind"], r["category"], r["language"], a, sc["passed"] if sc else "",
                            fp["passed"] if fp else "", sc["critical_correct"] if sc else "", sc["critical_total"] if sc else "",
                            u.get("input_tokens"), u.get("generation_tokens"), u.get("overhead_tokens"),
                            prep.get("overhead_tokens") if a == "optimized" else 0,
                            (u.get("embedding_tokens") or 0) + ((prep.get("embedding_tokens") or 0) if a == "optimized" else 0),
                            u.get("estimated_cost_usd"), e["latency_ms"], e["fallback_used"], e["mode_used"],
                            (e.get("retrieval") or {}).get("raw_turn_recall", ""), (e.get("retrieval") or {}).get("evidence_recall", ""),
                            (e["error"] or {}).get("code", ""), json.dumps(fails, ensure_ascii=False) if fails else ""])
    return run_dir


if __name__ == "__main__":  # pragma: no cover - live CLI
    import argparse
    import uuid

    from .main import build_app_state

    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*", default=None)
    ap.add_argument("--warm", nargs="*", default=[])
    ap.add_argument("--tenant", default="benchmark")
    ap.add_argument("--keep-sessions", action="store_true")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "benchmarks" / "results"))
    args = ap.parse_args()
    state = build_app_state()
    ids = args.cases if args.cases is not None else load_fixtures()["default_cases"]
    out = run_benchmark(state.gateway, args.tenant, ids, f"cli-{uuid.uuid4().hex[:12]}", keep_sessions=args.keep_sessions,
                        warm_ids=args.warm)
    run_dir = write_artifacts(out, Path(args.out))
    print(json.dumps(out["report"], indent=1, ensure_ascii=False))
    print("stopped_early:", out["stopped_early"], "| artifacts:", run_dir)
