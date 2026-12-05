#!/usr/bin/env python3
"""Export the measured release-gate benchmark evidence into frontend/public/evidence.json for the dashboard.

Source: benchmarks/results/case_results.json (merged by scripts/verify_release.py from live runs on the candidate).
Nothing here is estimated or invented: tokens are provider usage_metadata, costs are receipts x the verified price
table (labelled as estimates). Run: backend/.venv/bin/python scripts/export_ui_evidence.py
"""
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.accounting import summarize_receipts  # noqa: E402
from app.benchmark import _pairs, report  # noqa: E402

EXCLUDE_FROM_EFFICIENCY = ("fault_injection",)


def main() -> int:
    src = ROOT / "benchmarks" / "results" / "case_results.json"
    results = json.loads(src.read_text(encoding="utf-8"))
    eff = [r for r in results if r["category"] not in EXCLUDE_FROM_EFFICIENCY]
    rep = report(eff)
    cases = []
    for r in results:
        a = r["arms"]
        full, opt = a.get("full"), a.get("optimized")
        B, O_incl = _pairs([r], True)[0] if full and opt and not full["error"] and not opt["error"] else (None, None)
        _, O_excl = _pairs([r], False)[0] if B is not None else (None, None)
        prep = summarize_receipts(r["prep_receipts"])
        cases.append({
            "id": r["id"], "kind": r["kind"], "category": r["category"], "language": r["language"],
            "history_turns": r.get("history_turns"),
            "pass": {k: (None if e["error"] else (e["score"] or {}).get("passed")) for k, e in a.items()},
            "error": {k: (e["error"] or {}).get("code") for k, e in a.items() if e["error"]},
            "baseline_tokens": B, "optimized_tokens_incl_prep": O_incl, "optimized_tokens_excl_prep": O_excl,
            "prep_overhead_tokens": prep["overhead_tokens"], "embedding_tokens": prep["embedding_tokens"] +
            ((opt or {}).get("usage", {}).get("embedding_tokens") or 0),
            "net_pct_incl_prep": round(100 * (B - O_incl) / B, 2) if B and O_incl is not None else None,
            "net_pct_excl_prep": round(100 * (B - O_excl) / B, 2) if B and O_excl is not None else None,
            "cost_full_usd": (full or {}).get("usage", {}).get("estimated_cost_usd"),
            "cost_optimized_incl_prep_usd": None if not opt else round((opt["usage"].get("estimated_cost_usd") or 0) + prep["estimated_cost_usd"], 7),
            "latency_ms": {k: e["latency_ms"] for k, e in a.items()},
            "fallback_used": bool(opt and opt["fallback_used"]),
            "evidence_recall": ((opt or {}).get("retrieval") or {}).get("evidence_recall"),
            "run": r["_run"],
        })
    # Where the money goes: per-answer cost vs one-time setup, from the same receipts (no new numbers).
    breakdown = {}
    for kind in ("cold_start", "warm_session"):
        F = A = X = E = 0.0
        n = 0
        for r in eff:
            full, opt = r["arms"].get("full"), r["arms"].get("optimized")
            if r["kind"] != kind or not full or not opt:
                continue
            fc, oc = full["usage"].get("estimated_cost_usd"), opt["usage"].get("estimated_cost_usd")
            if fc is None or oc is None:
                continue
            n += 1
            F += fc
            A += oc
            for rc in r["prep_receipts"]:
                if rc["purpose"] == "embedding":
                    E += rc.get("estimated_cost_usd") or 0
                else:
                    X += rc.get("estimated_cost_usd") or 0
        if n:
            breakdown[kind] = {
                "cases": n, "full_usd": round(F, 6), "answer_only_usd": round(A, 6),
                "answer_only_pct": round(100 * (F - A) / F, 2) if F else None,
                "fact_extraction_usd": round(X, 6), "history_embedding_usd": round(E, 6),
                "setup_usd": round(X + E, 6), "total_usd": round(A + X + E, 6),
                "total_pct": round(100 * (F - A - X - E) / F, 2) if F else None,
            }
    commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()  # nosec
    out = {
        "source": "benchmarks/results/case_results.json (live Vertex AI runs on the release candidate)",
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "exported_from_commit": commit,
        "measured": True, "model": "gemini-3.8-flash", "embed_model": "gemini-embedding-2",
        "definition": "B = full-history generation tokens; O = optimized generation + fallback + one-time fact extraction "
                      "(when 'incl. prep'). Weighted (ΣB−ΣO)/ΣB. Embeddings reported separately. Costs are estimates from "
                      "receipts × verified price table, not an invoice.",
        "per_arm": rep["per_arm"], "savings": rep["savings"], "cost": rep["cost"], "cost_breakdown": breakdown, "quality": rep["quality"],
        "cases": cases, "case_count": len(cases),
        "limitations": ["Single run per case on frozen synthetic fixtures: descriptive evidence only.",
                        "Most histories are ~2k tokens; savings grow with history length.",
                        "Costs are estimates; Cloud Billing not yet reconciled."],
    }
    dest = ROOT / "frontend" / "public" / "evidence.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {dest.relative_to(ROOT)}: {len(cases)} cases; cold incl prep "
          f"{rep['savings']['cold_start_including_all_prep']['weighted_pct']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
