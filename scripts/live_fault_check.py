#!/usr/bin/env python3
"""Live recovery check (QA 17.7 'Recovery'): injects the gateway's built-in `retrieval_miss` fault (the first
optimized assembly drops retrieved turns AND pinned facts) on a frozen case and records whether the guard expands
context and still answers correctly. Uses the candidate's unmodified gateway code and the existing budget caps.

Run from backend/:  APP_LIVE_ENABLED=true .venv/bin/python ../scripts/live_fault_check.py --case L03
"""
import argparse
import json
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.benchmark import (JSON_INSTRUCTION, _arm_entry, fixture_hashes, git_state, load_fixtures,  # noqa: E402
                           report, retrieval_recall, write_artifacts)
from app.db import now_iso  # noqa: E402
from app.main import build_app_state  # noqa: E402
from app.provider import CALL_CONTEXT  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="L03")
    args = ap.parse_args()
    st = build_app_state()
    gw, s = st.gateway, st.settings
    case = {c["id"]: c for c in load_fixtures()["cases"]}[args.case]
    rid = f"fault-{uuid.uuid4().hex[:10]}"
    cid = f"{case['id']}+fault"
    tok = CALL_CONTEXT.set({"run_id": rid, "case_id": cid})
    t0 = time.perf_counter()
    before = gw.repo.budget_get()
    try:
        sid = gw.repo.create_session("benchmark", "balanced", f"benchmark:{cid}:{rid}")["session_id"]
        rows = gw.vault.append("benchmark", sid, [(t["role"], t["content"], {"source": "fixture", "case": cid})
                                                  for t in case["history"]])
        cmp = gw.compare_on_history("benchmark", sid, rows, case["question"] + JSON_INSTRUCTION, "balanced", f"{rid}:{cid}",
                                    fault="retrieval_miss", json_schema=case["answer_schema"],
                                    max_output=s.benchmark_output_tokens, arms=("full", "optimized"))
        facts = gw.repo.list_facts("benchmark", sid)
        res = {"id": cid, "kind": "cold_start", "category": "fault_injection", "language": case["language"],
               "history_turns": len(rows), "arms": {}, "savings": cmp["savings"], "prep": cmp["prep"]["summary"],
               "prep_receipts": cmp["prep"]["receipts"], "prep_warnings": cmp["prep"]["warnings"],
               "facts": [{"key": f["key"], "value": f["value"], "status": f["status"]} for f in facts],
               "fault": "retrieval_miss (first assembly drops retrieved turns and pinned facts)"}
        for name, arm in cmp["arms"].items():
            e = _arm_entry(name, arm, case["expected"], case["critical_keys"])
            if name == "optimized":
                e["retrieval"] = retrieval_recall(case.get("source_turn_indexes") or [], rows, arm["context"], facts)
            res["arms"][name] = e
        res["stopped"] = None
        gw.repo.delete_session("benchmark", sid)
        gw.clear_caches("benchmark", sid)
    finally:
        CALL_CONTEXT.reset(tok)
    out = {"request_id": rid, "created_at": now_iso(), "git": git_state(), "fixtures_sha256": fixture_hashes(),
           "model": s.gemini_model, "embed_model": s.gemini_embed_model, "location": s.location,
           "settings": {"thinking_level": s.thinking_level, "max_output_tokens_benchmark": s.benchmark_output_tokens},
           "price_version": gw.prices.version, "cases_requested": [cid], "cases_completed": 1, "stopped_early": None,
           "results": [res], "report": report([res]), "budget_before": before, "budget_after": gw.repo.budget_get(),
           "wall_clock_ms": int((time.perf_counter() - t0) * 1000),
           "note": "Deliberate fault injection; excluded from the efficiency suite, included in recovery/quality."}
    d = write_artifacts(out, ROOT / "benchmarks" / "results")
    o = res["arms"]["optimized"]
    print(json.dumps({"fallback_used": o["fallback_used"], "mode_used": o["mode_used"],
                      "pass": (o["score"] or {}).get("passed"), "error": o["error"],
                      "attempts": [{k: a.get(k) for k in ("stage", "mode", "failed_checks", "fault_injected")}
                                   for a in o["attempts"]],
                      "artifacts": str(d)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
