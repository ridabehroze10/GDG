#!/usr/bin/env python3
"""TokenEquity release gate (QA spec 17.2 / 17.7 / 17.8).

    python scripts/verify_release.py --run-local     # run local commands, record exit codes, then evaluate
    python scripts/verify_release.py                 # evaluate existing evidence only

Generates reports/RELEASE_GATE.md, reports/BENCHMARK_REPORT.md, reports/SECURITY_REPORT.md and the merged
benchmarks/results/{case_results.json,case_results.csv,usage_receipts.jsonl} from actual artifacts.

Exit code: 0 only if every gate is PASS. Missing, failed or stale evidence -> nonzero.
Even exit 0 is NOT a release approval: deployment requires an explicit human decision.
Never makes paid calls, never changes budget caps, never deploys.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
RESULTS = ROOT / "benchmarks" / "results"
MANIFEST = REPORTS / "evidence_manifest.json"
# Any change under these paths invalidates evidence produced on an earlier commit.
CODE_PATHS = ["backend/app", "backend/requirements.txt", "backend/pricing.json", "benchmarks/fixtures", "frontend/src",
              "frontend/package.json", "frontend/package-lock.json", "Dockerfile"]
# Live benchmark runs execute backend/app locally (not the container), so they depend only on these paths.
LIVE_PATHS = ["backend/app", "backend/requirements.txt", "backend/pricing.json", "benchmarks/fixtures"]
NOT_EFFICIENCY = ("fault_injection",)  # deliberately degraded runs: recovery/quality evidence only
SEC_IDS = [f"sec{i:02d}" for i in range(1, 17)]
REQUIRED_LANGS = {"english": ("english",), "urdu_script": ("urdu",), "roman_urdu": ("roman_urdu",),
                  "code_mixing": ("+", "mixed", "code")}
PASS, FAIL, NOTRUN, NA = "PASS", "FAIL", "NOT RUN", "NOT APPLICABLE"


def sh(cmd: list[str], cwd: Path = ROOT, out: Path | None = None, env: dict | None = None) -> int:
    with open(out, "w") if out else open(os.devnull, "w") as fh:
        try:
            return subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, env=env, check=False).returncode  # nosec B603
        except FileNotFoundError:
            return 127


def capture(cmd: list[str], cwd: Path = ROOT) -> str | None:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False).stdout.strip() or None  # nosec B603
    except FileNotFoundError:
        return None


def head() -> str:
    return capture(["git", "rev-parse", "HEAD"]) or "unknown"


def code_dirty() -> bool:
    return bool(capture(["git", "status", "--porcelain", "--", *CODE_PATHS]))


def same_code(commit: str | None, paths: list[str] | None = None) -> bool:
    if not commit or commit == "unknown":
        return False
    return subprocess.run(["git", "diff", "--quiet", commit, "HEAD", "--", *(paths or CODE_PATHS)], cwd=ROOT,  # nosec
                          check=False).returncode == 0


def tool(name: str) -> str | None:
    for d in filter(None, [os.getenv("TOOLS_BIN"), str(ROOT / "backend" / ".venv" / "bin")]):
        p = Path(d) / name
        if p.exists():
            return str(p)
    return shutil.which(name)


# ------------------------------------------------------------------ run local commands
def run_local(skip_trivy: bool) -> dict:
    REPORTS.mkdir(exist_ok=True)
    py = str(ROOT / "backend" / ".venv" / "bin" / "python")
    steps: dict[str, dict] = {}

    def step(name, cmd, cwd=ROOT, log=None, version_cmd=None, env=None):
        if cmd[0] is None:
            steps[name] = {"exit": None, "status": NOTRUN, "reason": "tool not installed"}
            return
        code = sh(cmd, cwd, REPORTS / (log or f"{name}.log"), env)
        steps[name] = {"exit": code, "cmd": " ".join(c.replace(str(ROOT) + "/", "") for c in cmd),
                       "version": capture(version_cmd) if version_cmd else None,
                       "ran_at": datetime.now(timezone.utc).isoformat()}

    env = {**os.environ, "PYTHONPATH": str(ROOT / "backend")}
    step("pytest", [py, "-m", "pytest", "backend/tests/unit", "backend/tests/integration", "backend/tests/security", "-q",
                    "-p", "no:cacheprovider", "--junitxml=reports/tests.xml"], version_cmd=[py, "-m", "pytest", "--version"],
         env=env)
    step("pip_audit", [tool("pip-audit"), "-r", "backend/requirements.txt", "-f", "json", "-o", "reports/python-audit.json"],
         version_cmd=[tool("pip-audit") or "false", "--version"])
    step("bandit", [tool("bandit"), "-r", "backend/app", "backend/scripts", "-f", "json", "-o", "reports/bandit.json", "-q"],
         version_cmd=[tool("bandit") or "false", "--version"])
    step("gitleaks_history", [tool("gitleaks"), "git", ".", "--redact", "--no-banner", "--report-format", "json",
                              "--report-path", "reports/gitleaks-history.json"], version_cmd=[tool("gitleaks") or "false", "version"])
    step("gitleaks_worktree", [tool("gitleaks"), "dir", ".", "--redact", "--no-banner", "--report-format", "json",
                               "--report-path", "reports/gitleaks-worktree.json"])
    fe = ROOT / "frontend"
    step("npm_ci", ["npm", "ci"], fe, "frontend-npm-ci.log", ["npm", "--version"])
    step("npm_lint", ["npm", "run", "lint"], fe, "frontend-lint.log")
    step("npm_build", ["npm", "run", "build"], fe, "frontend-build.log")
    code = sh(["npm", "audit", "--json"], fe, REPORTS / "npm-audit.json")
    steps["npm_audit"] = {"exit": code, "cmd": "npm audit --json", "ran_at": datetime.now(timezone.utc).isoformat()}
    trivy = tool("trivy")
    step("trivy_config", [trivy, "config", "--quiet", "--format", "json", "--output", "reports/trivy-config.json", "Dockerfile"],
         version_cmd=[trivy or "false", "--version"])
    image = os.getenv("CANDIDATE_IMAGE")
    if skip_trivy or not image:
        steps["trivy_image"] = {"exit": None, "status": NOTRUN,
                                "reason": "no locally built candidate image (CANDIDATE_IMAGE unset)" if not skip_trivy else "skipped"}
    else:
        step("trivy_image", [trivy, "image", "--quiet", "--scanners", "vuln,secret", "--format", "json", "--output",
                             "reports/trivy-image.json", image])
    manifest = {"commit": head(), "code_dirty_at_run": code_dirty(), "generated_at": datetime.now(timezone.utc).isoformat(),
                "candidate_image": image, "steps": steps}
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    return manifest


# ------------------------------------------------------------------ evidence readers
def load_json(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def junit() -> dict | None:
    p = REPORTS / "tests.xml"
    if not p.exists():
        return None
    root = ET.parse(p).getroot()  # nosec B314 - locally generated file
    cases = []
    for tc in root.iter("testcase"):
        status = "failed" if tc.find("failure") is not None or tc.find("error") is not None else (
            "skipped" if tc.find("skipped") is not None else "passed")
        cases.append({"name": tc.get("name"), "classname": tc.get("classname"), "status": status})
    return {"total": len(cases), "passed": sum(c["status"] == "passed" for c in cases),
            "failed": sum(c["status"] == "failed" for c in cases), "skipped": sum(c["status"] == "skipped" for c in cases),
            "cases": cases}


def fresh_runs() -> tuple[list[dict], list[dict]]:
    fresh, stale = [], []
    for f in sorted(glob.glob(str(RESULTS / "run_*" / "case_results.json"))):
        d = load_json(Path(f))
        if not d:
            continue
        d["_path"] = str(Path(f).relative_to(ROOT))
        g = d.get("git") or {}
        (fresh if (g.get("dirty") is False and same_code(g.get("commit"), LIVE_PATHS)) else stale).append(d)
    for f in sorted(glob.glob(str(RESULTS / "pre_candidate" / "*.json"))):
        d = load_json(Path(f))
        if d:
            d["_path"] = str(Path(f).relative_to(ROOT))
            stale.append(d)
    return fresh, stale


def merge_results(runs: list[dict]) -> list[dict]:
    """Latest result per case id across fresh runs (no cherry-picking: every fresh run is listed in the report)."""
    by: dict[str, dict] = {}
    for d in runs:
        for r in d["results"]:
            by[r["id"]] = {**r, "_run": d["request_id"], "_path": d["_path"]}
    return list(by.values())


# ------------------------------------------------------------------ gates
def gate_build(m, ju) -> tuple[str, str]:
    if not m:
        return NOTRUN, "no evidence manifest (run with --run-local)"
    s = m["steps"]
    bad = [k for k in ("npm_ci", "npm_lint", "npm_build", "pytest") if s.get(k, {}).get("exit") != 0]
    if bad:
        return FAIL, f"nonzero/absent exit: {bad}"
    if not ju or ju["failed"] or ju["total"] == 0:
        return FAIL, "tests.xml missing or has failures"
    return PASS, f"npm ci/lint/build exit 0; pytest {ju['passed']}/{ju['total']} passed"


def gate_security(m, ju) -> tuple[str, str, dict]:
    det: dict = {}
    if not m or not ju:
        return NOTRUN, "missing manifest or tests.xml", det
    names = " ".join(c["name"] for c in ju["cases"] if c["status"] == "passed").lower()
    failed = " ".join(c["name"] for c in ju["cases"] if c["status"] != "passed").lower()
    det["sec_missing"] = [s for s in SEC_IDS if s not in names]
    det["sec_failed"] = [s for s in SEC_IDS if s in failed]
    b = load_json(REPORTS / "bandit.json") or {}
    det["bandit"] = {sev: sum(1 for r in b.get("results", []) if r["issue_severity"] == sev) for sev in ("HIGH", "MEDIUM", "LOW")} if b else None
    pa = load_json(REPORTS / "python-audit.json")
    det["pip_audit_vulns"] = sum(len(x.get("vulns", [])) for x in pa["dependencies"]) if pa else None
    na = load_json(REPORTS / "npm-audit.json")
    det["npm_audit"] = (na or {}).get("metadata", {}).get("vulnerabilities")
    gh, gw = load_json(REPORTS / "gitleaks-history.json"), load_json(REPORTS / "gitleaks-worktree.json")
    det["gitleaks"] = {"history": None if gh is None else len(gh), "worktree": None if gw is None else len(gw)}
    img_commit = (REPORTS / "candidate-image-commit.txt").read_text().strip() if (REPORTS / "candidate-image-commit.txt").exists() else None
    ti = load_json(REPORTS / "trivy-image.json")
    det["trivy_image_commit"] = img_commit
    accept = load_json(REPORTS / "risk_acceptance.json") or {}  # written ONLY by a human reviewer
    accepted = set(accept.get("accepted_vulnerability_ids", []))
    if ti and same_code(img_commit):
        sev: dict = {}
        fixable_hc, unfixable_hc = set(), set()
        for r in ti.get("Results", []):
            for v in r.get("Vulnerabilities") or []:
                sev[v["Severity"]] = sev.get(v["Severity"], 0) + 1
                if v["Severity"] in ("CRITICAL", "HIGH"):
                    (fixable_hc if v.get("FixedVersion") else unfixable_hc).add(f"{v['VulnerabilityID']}:{v['PkgName']}")
        det["trivy_image"] = sev
        det["trivy_fixable_high_critical"] = sorted(fixable_hc)
        det["trivy_unfixable_high_critical"] = sorted(unfixable_hc)
        det["trivy_unaccepted_unfixable"] = sorted(x for x in unfixable_hc if x.split(":")[0] not in accepted)
        det["trivy_secrets"] = sum(len(r.get("Secrets") or []) for r in ti.get("Results", []))
        det["image_id"] = (REPORTS / "candidate-image-id.txt").read_text().strip() if (REPORTS / "candidate-image-id.txt").exists() else None
    else:
        det["trivy_image"] = NOTRUN if not ti else f"STALE (scanned {str(img_commit)[:8]})"
    tc = load_json(REPORTS / "trivy-config.json")
    det["trivy_config_failures"] = [(x["Severity"], x["ID"]) for r in (tc or {}).get("Results", []) for x in r.get("Misconfigurations") or []] if tc else None
    problems = []
    if det["sec_missing"] or det["sec_failed"]:
        problems.append(f"SEC tests missing={det['sec_missing']} failed={det['sec_failed']}")
    if det["bandit"] is None or det["bandit"]["HIGH"] or det["bandit"]["MEDIUM"]:
        problems.append(f"bandit {det['bandit']}")
    if det["pip_audit_vulns"] is None or det["pip_audit_vulns"]:
        problems.append(f"pip-audit {det['pip_audit_vulns']}")
    if not det["npm_audit"] or det["npm_audit"].get("high") or det["npm_audit"].get("critical"):
        problems.append(f"npm audit {det['npm_audit']}")
    if None in det["gitleaks"].values() or any(det["gitleaks"].values()):
        problems.append(f"gitleaks {det['gitleaks']}")
    if not isinstance(det["trivy_image"], dict):
        problems.append(f"container image vulnerability scan {det['trivy_image']} (mandatory before deploy)")
    else:
        if det["trivy_fixable_high_critical"]:
            problems.append(f"{len(det['trivy_fixable_high_critical'])} fixable HIGH/CRITICAL image findings")
        if det["trivy_unaccepted_unfixable"]:
            problems.append(f"{len(det['trivy_unaccepted_unfixable'])} HIGH/CRITICAL image findings without upstream fix "
                            "need written human risk acceptance (reports/risk_acceptance.json)")
        if det["trivy_secrets"]:
            problems.append(f"{det['trivy_secrets']} secrets in image")
    if problems:
        return (NOTRUN if all("NOT RUN" in p for p in problems) else FAIL), "; ".join(problems), det
    return PASS, "SEC01-SEC16 pass; scanners clean", det


def gate_benchmarks(results: list[dict], latest: dict | None) -> dict[str, tuple[str, str]]:
    g: dict[str, tuple[str, str]] = {}
    if not results:
        msg = "no live benchmark evidence for the candidate commit"
        return {k: (NOTRUN, msg) for k in ("Evidence", "Quality", "Efficiency", "Coverage", "Recovery")}
    paired = [r for r in results if {"full", "optimized"} <= set(r["arms"])]
    unknown = [r["id"] for r in paired if any(rc.get("usage_missing") or rc.get("status") == "unknown_usage"
                                             for e in (r["arms"]["full"], r["arms"]["optimized"]) for rc in e["receipts"])
               or any(rc.get("usage_missing") for rc in r["prep_receipts"])]
    errors = [r["id"] for r in paired if r["arms"]["full"]["error"] or r["arms"]["optimized"]["error"]]
    g["Evidence"] = (FAIL, f"unknown usage in {unknown}; arm errors in {errors}") if unknown or errors else \
        (PASS, f"complete receipts for {len(paired)} paired cases")
    crit = [r["id"] for r in paired if r["arms"]["optimized"]["score"] and
            r["arms"]["optimized"]["score"]["critical_correct"] < r["arms"]["optimized"]["score"]["critical_total"]]
    fp = sum(1 for r in paired if (r["arms"]["full"]["score"] or {}).get("passed"))
    op = sum(1 for r in paired if (r["arms"]["optimized"]["score"] or {}).get("passed"))
    reg = [r["id"] for r in paired if (r["arms"]["full"]["score"] or {}).get("passed") and not (r["arms"]["optimized"]["score"] or {}).get("passed")]
    g["Quality"] = (FAIL, f"critical failures {crit}; regressions {reg}; full {fp} vs optimized {op}") if crit or op < fp else \
        (PASS, f"optimized {op}/{len(paired)} vs full {fp}/{len(paired)}; 0 critical failures; individual regressions: {reg or 'none'}")
    from_rep = aggregate([r for r in paired if r["category"] not in NOT_EFFICIENCY])
    w = from_rep["cold_incl"]["weighted_pct"]
    g["Efficiency"] = (NOTRUN, "weighted savings unknown") if w is None else (
        (PASS if w > 0 else FAIL), f"weighted net generation-token savings incl. all prep on cold long-context cases: {w}%")
    langs = {r["language"] for r in paired}
    have = {k: any(any(t in lang for t in toks) for lang in langs) for k, toks in REQUIRED_LANGS.items()}
    have["urdu_script"] = any(lang == "urdu" or lang.startswith("urdu") for lang in langs)
    corr = any(r["category"].startswith("correction") for r in paired)
    fb = any(r["arms"]["optimized"]["fallback_used"] for r in paired)
    missing = [k for k, v in have.items() if not v] + ([] if corr else ["correction"]) + ([] if fb else ["live fallback"])
    n = len({r["id"] for r in paired})
    g["Coverage"] = (PASS, f"{n} live paired cases; all required classes present") if n >= 8 and not missing else \
        (NOTRUN, f"{n} distinct live paired cases on candidate (need >=8); missing classes: {missing}")
    g["Recovery"] = (PASS, "live fallback observed on candidate") if fb else \
        (NOTRUN, "no live fallback on candidate commit (mocked fault-injection tests pass locally)")
    return g


def aggregate(paired: list[dict]) -> dict:
    sys.path.insert(0, str(ROOT / "backend"))
    from app.benchmark import report  # noqa: E402  (pure function, no network)
    rep = report(paired)
    s = rep["savings"]
    return {"report": rep, "cold_incl": s["cold_start_including_all_prep"], "cold_excl": s["cold_start_excluding_prep"],
            "gross": s["cold_start_gross_input_reduction"], "warm_incl": s["warm_session_including_all_prep"]}


def gate_budget(latest: dict | None) -> tuple[str, str, dict | None]:
    b = (latest or {}).get("budget_after")
    if not b:
        return NOTRUN, "no budget snapshot in candidate evidence", None
    s = latest.get("settings", {})
    caps = {"usd": 2.75, "gen": 100, "emb": 150}
    appr = load_json(REPORTS / "budget_approval.json")  # written ONLY by the project owner
    if appr:
        caps = {"usd": appr["caps"]["usd"], "gen": appr["caps"]["generation_calls"], "emb": appr["caps"]["embedding_calls"]}
    within = b["settled_usd"] + b["reserved_usd"] <= caps["usd"] and b["generation_calls"] <= caps["gen"] and b["embedding_calls"] <= caps["emb"]
    detail = (f"settled ${b['settled_usd']:.4f} (incl. unreconciled ${b['unreconciled_usd']:.4f}) of ${caps['usd']}; "
              f"generation {b['generation_calls']}/{caps['gen']}; embeddings {b['embedding_calls']}/{caps['emb']}; "
              f"kill switch enabled={b['enabled']}")
    if not within:
        return FAIL, detail, b
    remaining_gen = caps["gen"] - b["generation_calls"]
    if remaining_gen < 12 and not appr:
        return FAIL, detail + f" — only {remaining_gen} generation calls left: insufficient for remaining mandatory live coverage", b
    return PASS, detail, b


# ------------------------------------------------------------------ writers
def write_merged(results: list[dict]) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "case_results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(RESULTS / "usage_receipts.jsonl", "w", encoding="utf-8") as f:
        for r in results:
            for rc in r["prep_receipts"] + [rc for e in r["arms"].values() for rc in e["receipts"]]:
                f.write(json.dumps({**rc, "case_id": rc.get("case_id") or r["id"]}, ensure_ascii=False) + "\n")
    rows = []
    for r in results:
        for a, e in r["arms"].items():
            sc = e["score"] or {}
            rows.append([r["id"], r["_run"], r["category"], r["language"], a, sc.get("passed", ""),
                         (e.get("first_pass_score") or {}).get("passed", ""), sc.get("critical_correct", ""),
                         sc.get("critical_total", ""), e["usage"].get("input_tokens"), e["usage"].get("generation_tokens"),
                         e["usage"].get("overhead_tokens"), r["prep"].get("overhead_tokens") if a == "optimized" else 0,
                         e["usage"].get("estimated_cost_usd"), e["latency_ms"], e["fallback_used"], (e["error"] or {}).get("code", ""),
                         json.dumps({k: v for k, v in sc.get("fields", {}).items() if not v["correct"]}, ensure_ascii=False)])
    with open(RESULTS / "case_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["case", "run", "category", "language", "arm", "pass_final", "pass_first_attempt", "critical_correct",
                    "critical_total", "input_tokens", "generation_tokens", "overhead_tokens", "prep_overhead_tokens",
                    "cost_usd", "latency_ms", "fallback", "error", "failed_fields"])
        w.writerows(rows)


def md_table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join("" if c is None else str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def benchmark_md(fresh_res, fresh, stale) -> str:
    L = ["# Benchmark report (generated by scripts/verify_release.py from artifacts)", "",
         f"Candidate commit: `{head()}`  ·  generated {datetime.now(timezone.utc).isoformat(timespec='seconds')}", ""]

    def section(title, res, runs, note):
        L.extend([f"## {title}", "", note, ""])
        if not res:
            L.extend(["_No results._", ""])
            return
        paired = [r for r in res if {"full", "optimized"} <= set(r["arms"])]
        ag = aggregate(paired)
        rep = ag["report"]
        L.append("Runs: " + ", ".join(f"`{d['_path']}` (commit {(d.get('git') or {}).get('commit', 'n/a')[:8]}, "
                                      f"dirty={(d.get('git') or {}).get('dirty', 'n/a')})" for d in runs))
        L.append("")
        pa = rep["per_arm"]
        L.append(md_table(["arm", "cases", "pass final", "pass 1st attempt", "critical", "input tok", "generation tok (in arm)",
                           "cost USD (arm only)", "median latency ms", "fallbacks", "errors", "unknown-usage calls"],
                          [[a, v["cases"], v["task_pass_final"], v["task_pass_first_attempt"],
                            f"{v['critical_correct']}/{v['critical_total']}", v["input_tokens"], v["generation_tokens"],
                            v["estimated_cost_usd"], v["median_latency_ms"], v["fallbacks"], v["errors"], v["unknown_usage_calls"]]
                           for a, v in pa.items()]))
        L.append("")
        s = rep["savings"]
        rows = []
        for k in ("cold_start_including_all_prep", "cold_start_excluding_prep", "cold_start_gross_input_reduction",
                  "warm_session_including_all_prep", "short_history_bypass", "cold_start_including_all_prep_known_only"):
            a = s[k]
            rows.append([k, a.get("cases"), a.get("sum_baseline"), a.get("sum_optimized"), a.get("weighted_pct"),
                         (round(a["median_pct"], 2) if a.get("median_pct") is not None else None), f"{a.get('min_pct')} … {a.get('max_pct')}", a.get("negative_cases"),
                         a.get("reason") or a.get("label") or ""])
        L.append(md_table(["metric", "cases", "ΣB", "ΣO", "weighted %", "median %", "range %", "negative cases", "note"], rows))
        L.append("")
        L.append(f"Embedding tokens (prep + query; separate model/price): {s['embedding_tokens_total']}. "
                 f"Excluded (arm errors): {s['excluded_cases_with_arm_errors'] or 'none'}.")
        c = rep["cost"]["cold_start"]
        L.append(f"Estimated cost, cold-start: full ${c['full_usd']} vs optimized incl. prep+embeddings "
                 f"${c['optimized_incl_prep_and_embeddings_usd']} → net ${c['net_usd_saved']} ({c['net_pct']}%).")
        q = rep["quality"]
        L.append(f"Quality: regressions {q['regressions_full_pass_optimized_fail'] or 'none'}; optimized critical failures "
                 f"{[x['id'] for x in q['optimized_critical_failures']] or 'none'}; answer disagreements "
                 f"{q['answer_disagreements_full_vs_optimized'] or 'none'}; evidence recall {q['mean_evidence_recall']} "
                 f"(raw turn recall {q['mean_raw_turn_recall']}); fallback rate {q['fallback_rate_optimized']}; "
                 f"prep warnings {q['prep_warnings'] or 'none'}.")
        L.append("")
        from app.benchmark import _pairs  # noqa: E402

        def bo(r):
            if not {"full", "optimized"} <= set(r["arms"]) or r["arms"]["full"]["error"] or r["arms"]["optimized"]["error"]:
                return [None, None, None]
            B, O = _pairs([r], True)[0]
            return [B, O, round(100 * (B - O) / B, 2) if B and O is not None else "UNKNOWN"]
        L.append(md_table(["case", "category", "language", "full", "last-N", "optimized", "B", "O incl prep", "net %",
                           "opt latency ms", "full latency ms"],
                          [[r["id"], r["category"], r["language"]] +
                           [("ERR " + r["arms"][a]["error"]["code"]) if r["arms"].get(a, {}).get("error") else
                            (r["arms"][a]["score"]["passed"] if a in r["arms"] and r["arms"][a]["score"] else "—")
                            for a in ("full", "truncated", "optimized")] +
                           bo(r) + [r["arms"]["optimized"]["latency_ms"] if "optimized" in r["arms"] else None,
                            r["arms"]["full"]["latency_ms"] if "full" in r["arms"] else None] for r in res]))
        L.append("")

    section("Candidate-commit evidence (counts toward the gate)", fresh_res, fresh,
            "Live Gemini/Vertex runs whose recorded commit has no code/fixture/pricing difference from the candidate.")
    for d in stale:
        res = d["results"]
        if any("prep_receipts" not in r for r in res):
            L.extend([f"## STALE legacy evidence: {d['_path']}", "", "Legacy format without per-case prep receipts: "
                      "net-including-prep cannot be recomputed. Not counted; see raw file.", ""])
            continue
        for r in res:  # legacy files lack 'kind'
            r.setdefault("kind", "cold_start")
            for e in r["arms"].values():
                e.setdefault("first_pass_score", e.get("score"))
                e.setdefault("generation_attempts", 1)
        section(f"STALE evidence: {d['_path']}", res, [d],
                "Produced before the candidate commit (code changed since). Informative only; does NOT count toward the gate.")
    L.extend(["## Methodology and limitations", "",
              "- Controlled replay of frozen synthetic histories (`benchmarks/fixtures`, sha256 recorded per run); same model, "
              "system instruction, JSON answer schema, temperature 0 and output budget per arm; deterministic scoring of "
              "predeclared critical fields.",
              "- B = full-history generation total tokens (input+output+thinking from provider usage_metadata). O = optimized "
              "generation + fallbacks + in-arm overhead + ALL one-time prep (fact extraction) for that case. Weighted "
              "(ΣB−ΣO)/ΣB. Embedding tokens are reported separately (different model, ~19x cheaper per token).",
              "- Tiny curated sample, single run per case, one model: descriptive evidence only; no confidence intervals; "
              "no claim of universal quality parity. Router thresholds were calibrated on the 10 default cases; only the "
              "held-out IDs are out-of-sample.",
              "- Costs are estimates from receipts × the verified price table (introductory Gemini 3.8 Flash pricing valid "
              "through 2026-12-31; standard pricing doubles from 2027-01-01). Not reconciled against Cloud Billing yet.",
              "- Untested: Urdu-script native-speaker review, long multi-session chats, provider-side context caching baseline, "
              "concurrency under real load.", ""])
    return "\n".join(L)


def security_md(m, ju, sec_status, det) -> str:
    notes = REPORTS / "security_review_notes.md"
    L = ["# Security report (generated by scripts/verify_release.py from scanner artifacts)", "",
         f"Candidate commit: `{head()}`  ·  gate: **{sec_status[0]}** — {sec_status[1]}", "", "## Scanners", ""]
    rows = []
    for k, v in (m or {}).get("steps", {}).items():
        rows.append([k, v.get("exit"), v.get("status", ""), (v.get("version") or "").splitlines()[0] if v.get("version") else "",
                     v.get("reason") or v.get("cmd", "")])
    L.append(md_table(["step", "exit", "status", "version", "command / reason"], rows))
    L.extend(["", "## Findings", "",
              f"- SEC01–SEC16 missing: {det.get('sec_missing')} · failed: {det.get('sec_failed')}",
              f"- Bandit: {det.get('bandit')}", f"- pip-audit vulnerabilities: {det.get('pip_audit_vulns')}",
              f"- npm audit: {det.get('npm_audit')}", f"- Gitleaks (redacted): {det.get('gitleaks')}",
              f"- Trivy container image (commit {str(det.get('trivy_image_commit'))[:8]}, image {det.get('image_id')}): {det.get('trivy_image')}",
              f"- Fixable HIGH/CRITICAL: {det.get('trivy_fixable_high_critical')}",
              f"- HIGH/CRITICAL without upstream fix: {len(det.get('trivy_unfixable_high_critical') or [])} "
              f"(not risk-accepted: {len(det.get('trivy_unaccepted_unfixable') or [])})", f"- Trivy Dockerfile misconfig: {det.get('trivy_config_failures')}",
              ""])
    if ju:
        L.extend(["## Security tests", "", md_table(["test", "status"], [[c["name"], c["status"]] for c in ju["cases"]
                                                                       if "security" in (c["classname"] or "")]), ""])
    if notes.exists():
        L.extend(["## Reviewer notes (manual review, not generated)", "", notes.read_text()])
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-local", action="store_true")
    ap.add_argument("--skip-trivy-image", action="store_true")
    args = ap.parse_args()
    REPORTS.mkdir(exist_ok=True)
    if args.run_local:
        run_local(args.skip_trivy_image)
    m = load_json(MANIFEST)
    ju = junit()
    gates: dict[str, tuple[str, str]] = {}
    commit = head()
    stale_local = None
    if m and (m["commit"] != commit and not same_code(m["commit"]) or m.get("code_dirty_at_run")):
        stale_local = f"local evidence from {m['commit'][:8]} (dirty={m.get('code_dirty_at_run')}) is stale vs {commit[:8]}"
    if code_dirty():
        stale_local = "uncommitted changes in code paths: evidence cannot be tied to a commit"
    gates["Build"] = gate_build(m, ju)
    sec = gate_security(m, ju)
    gates["Security"] = sec[:2]
    fresh, stale = fresh_runs()
    results = merge_results(fresh)
    latest = fresh[-1] if fresh else None
    b = gate_budget(latest)
    gates["Budget"] = b[:2]
    gates.update(gate_benchmarks(results, latest))
    priv_names = ("sec02", "sec10", "sec12", "sec13")
    passed = " ".join(c["name"] for c in (ju or {}).get("cases", []) if c["status"] == "passed").lower()
    gates["Privacy"] = (PASS, "isolation, redaction, deletion and cache-scoping tests pass") if ju and all(n in passed for n in priv_names) \
        else (FAIL if ju else NOTRUN, "privacy tests missing/failed")
    if stale_local:
        for k in ("Build", "Security", "Privacy"):
            gates[k] = (FAIL, f"STALE: {stale_local}")
    if results:
        write_merged(results)
    (REPORTS / "BENCHMARK_REPORT.md").write_text(benchmark_md(results, fresh, stale), encoding="utf-8")
    (REPORTS / "SECURITY_REPORT.md").write_text(security_md(m, ju, sec[:2], sec[2]), encoding="utf-8")
    all_pass = all(v[0] == PASS for v in gates.values())
    claims = [
        ["Raw vault stores exact Unicode, append-only, tenant-scoped", "unit/test_vault, security SEC02/SEC05/SEC12", gates["Privacy"][0]],
        ["Fact ledger with provenance + supersession", "unit/test_ledger, integration/test_gateway, live facts in case_results.json",
         gates["Quality"][0]],
        ["Hybrid retrieval + guarded assembly + fallback", "unit/test_retrieval/test_assembler, integration fault-injection; live fallback",
         gates["Recovery"][0]],
        ["Net token savings after all overhead", "BENCHMARK_REPORT.md (weighted, incl. prep)", gates["Efficiency"][0]],
        ["Quality preserved vs full context", "BENCHMARK_REPORT.md per-case table", gates["Quality"][0]],
        ["Multilingual (English / Urdu / Roman Urdu / code-mix)", "Coverage gate", gates["Coverage"][0]],
        ["Spend bounded by persistent atomic guard", "unit/test_budget, SEC07/SEC08/SEC09/SEC16, budget snapshot", gates["Budget"][0]],
        ["Secure for private judge access", "SECURITY_REPORT.md", gates["Security"][0]],
    ]
    L = ["# Release gate (generated by scripts/verify_release.py — do not hand-edit)", "",
         f"- Candidate commit: `{commit}`", f"- Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
         f"- Local evidence manifest: commit `{(m or {}).get('commit', 'none')}` at {(m or {}).get('generated_at')}",
         f"- Live benchmark runs on candidate: {[d['_path'] for d in fresh] or 'none'}",
         f"- Stale runs (not counted): {[d['_path'] for d in stale] or 'none'}", "",
         "## Commands", "", "```", "python scripts/verify_release.py --run-local   # runs:"]
    L += [f"  [{k}] exit={v.get('exit')} :: {v.get('cmd') or v.get('reason')}" for k, v in (m or {}).get("steps", {}).items()]
    L += ["```", "", f"Tests: {ju['passed']}/{ju['total']} passed, {ju['failed']} failed, {ju['skipped']} skipped (reports/tests.xml)"
          if ju else "Tests: NOT RUN", "", "## Gates", "",
          md_table(["gate", "status", "evidence"], [[k, f"**{v[0]}**", v[1]] for k, v in gates.items()]), "",
          "## Claim → evidence", "", md_table(["claim", "evidence", "status"], claims), "",
          "## Remaining budget", "", gates["Budget"][1], "",
          "## Decision", "",
          f"Automated gate result: **{'ALL GATES PASS' if all_pass else 'NO-GO'}**.",
          "", "Human sign-off (required before any deployment; not inferable from this file):", "",
          "- Reviewer: ____________________  Decision: GO / NO-GO  Date: __________",
          "- Public access: separately authorized? yes / no", ""]
    blockers = REPORTS / "blockers.md"
    if blockers.exists():
        L += ["## Blockers and deviations (manual notes)", "", blockers.read_text()]
    (REPORTS / "RELEASE_GATE.md").write_text("\n".join(L), encoding="utf-8")
    for k, v in gates.items():
        print(f"{k:10s} {v[0]:8s} {v[1]}")
    print("RESULT:", "ALL GATES PASS (human approval still required)" if all_pass else "NO-GO", file=sys.stderr)
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
