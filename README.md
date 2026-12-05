# TokenEquity: compress tokens, not intelligence

TokenEquity is a REST middleware and observability layer for LLM chat apps on **Gemini via Vertex AI**. It treats
conversation context like virtual memory:

- it keeps every original message in a Firestore vault
- it pages relevant older turns back into the prompt with hybrid retrieval
- it pins source-linked facts from a ledger
- it measures, with real provider token receipts, whether the smaller context saves tokens and keeps answers correct

The authoritative spec is `TokenEquity_Build_Specification (1).md`.

> **Status (2026-12-05):** code complete for the P0 slice, with 42 passing unit and API tests (fake provider, in-memory
> store). **Not yet verified against live Google Cloud.** No live Gemini call, Firestore write, benchmark or deployment
> has run yet, so this README contains **no measured results**. See *Verification log* below.

## Architecture

```
client -> FastAPI (backend/app/main.py)
  gateway.py   chat / compare / search / recall orchestration, bounded expansion ladder
  vault.py     exact Unicode turns, SHA-256, immutable except delete
  retrieval.py cosine (Vertex embeddings) + Unicode lexical/char n-gram/Roman-Urdu skeleton, fused by RRF
  ledger.py    one structured-output extraction call per new fact-bearing user turn; server validates verbatim
               quotes and numbers; corrections supersede with provenance
  assembler.py role-safe prompt: trusted system + verbatim message + pinned facts + recent window + retrieved
               turns (as labelled UNTRUSTED reference data)
  guard.py     pre-generation integrity checks; response checks; expansion efficient->balanced->strict->full
  provider.py  google-genai (enterprise/Vertex mode, ADC) behind MeteredProvider = budget circuit breaker
  accounting.py price table (operator-verified), cost bounds, receipts, net-savings arithmetic
  benchmark.py three-arm controlled replay over frozen synthetic fixtures
  db.py        Firestore repository (transactions for seq + budget) / in-memory repo for tests
frontend/      React + Vite + TS dashboard (Playground, Memory Vault, Quality Lab, Usage & Budget, Integration)
```

### Budget circuit breaker (P0)

Every billable call first reserves a conservative upper-bound cost in a Firestore transaction on `budget/current`.
The bound assumes 1 token per character of input, plus the maximum output, plus the thinking reserve, times a 1.5 safety margin. The call is
refused if any of these is true:

- reserved + settled + bound would exceed `APP_AI_BUDGET_USD` (default **$2.75**)
- the generation call count would exceed 100, or the embedding call count would exceed 150
- the kill switch is engaged
- `APP_LIVE_ENABLED` is false
- the model has **no operator-verified price** in `pricing.json`. A zero price is never assumed.

After each call the reservation is settled with the reported usage. Failed or unknown-usage calls keep the full
reservation as spend ("unreconciled"). Counters survive restarts. This is an application-level guard. It is **not** an
account-wide cap and cannot see Antigravity or any other spend in the project.

## Setup

Your Desktop folder syncs to iCloud Drive. The virtualenv and `node_modules` therefore live in `*.nosync` folders,
which iCloud skips, behind symlinks. Without this, Python imports hang reading iCloud-managed files.

```bash
# backend
cd backend
python3.13 -m venv .venv.nosync && ln -s .venv.nosync .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env            # fill project, models; keep APP_LIVE_ENABLED=false until pricing.json is verified
.venv/bin/python -m pytest -q   # fake provider + in-memory store; no network, no spend

# Google Cloud auth (ADC; no API keys)
gcloud auth login
gcloud config set project <EVENT_PROJECT_ID>
gcloud auth application-default login
gcloud auth application-default set-quota-project <EVENT_PROJECT_ID>

# live smoke (Firestore only, then 3 tiny guarded AI calls)
.venv/bin/python -m scripts.smoke
.venv/bin/python -m scripts.smoke --live

.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend (separate terminal)
cd frontend
mkdir -p node_modules.nosync && ln -sfn node_modules.nosync node_modules
npm ci && npm run dev           # http://localhost:5173 (proxies /api and /health)
npm run build                   # served by FastAPI from frontend/dist
```

For offline UI work only, `STORAGE_BACKEND=memory` uses a non-persistent in-memory store. It is labelled in the top bar.

### Benchmark (CLI)

```bash
cd backend && APP_LIVE_ENABLED=true .venv/bin/python -m app.benchmark --cases L01 L02 L03 [--warm W01]
# writes benchmarks/results/run_<UTC>/{case_results.json,case_results.csv,usage_receipts.jsonl}
```

There are 20 frozen synthetic cases plus 1 warm-session workload in `benchmarks/fixtures/benchmark.json` (built by
`build_fixtures.py`; sha256 recorded per run). The default 10 (L01–L04, U01, U02, U04, U05, C01, C02) were used for router
calibration. U03, C03, A01, A02, N01, Q01, D02, G01 and X01 are held out. A cold case costs 3 arm generations + 1 extraction
+ 2–3 embedding requests.

### Release gate

```bash
TOOLS_BIN=<dir with bandit/pip-audit> backend/.venv/bin/python scripts/verify_release.py --run-local
```

This runs tests, scanners and the frontend gate, then writes `reports/RELEASE_GATE.md`, `BENCHMARK_REPORT.md` and
`SECURITY_REPORT.md` from the artifacts. It exits nonzero when evidence is missing, failed or stale against the commit.
A zero exit is still not a deployment approval.

## Cloud Run deployment

```bash
cp cloud-env.example.yaml cloud-env.yaml   # fill non-secret values
gcloud run deploy tokenequity --source . --project <PROJECT> --region <REGION> \
  --service-account <RUNTIME_SA> --no-allow-unauthenticated --min-instances 0 --max-instances 1 \
  --cpu 1 --memory 512Mi --concurrency 2 --timeout 60 --env-vars-file cloud-env.yaml \
  --set-secrets APP_API_KEY=<secret-name>:latest
```

- The runtime service account needs `roles/aiplatform.user` and `roles/datastore.user`, plus Secret Manager accessor on the one secret.
- `pricing.json` must exist in `backend/` before the build.
- The service is private by default. For the demo, use `gcloud run services proxy tokenequity --region <REGION>`.

## API

| Method | Path | Notes |
|---|---|---|
| GET | /health | readiness, no secrets |
| POST | /api/sessions | server-generated UUID |
| POST | /api/sessions/{id}/append | load scripted/fixture history (no model calls) |
| POST | /api/chat | `{session_id, message, mode, request_id, inject_fault?}` |
| POST | /api/compare | full / last-N / TokenEquity on an immutable snapshot; no history writes |
| GET | /api/memory/{id} · /api/facts/{id} · /api/stats/{id} | tenant-scoped |
| POST | /api/memory/search · /api/recall | hybrid search; recall by ID within the session only |
| POST | /api/benchmark | bounded case IDs, sequential, partial results on budget/quota stop |
| DELETE | /api/sessions/{id} | recursive delete of turns, embeddings, facts, receipts, requests + caches |
| GET | /api/budget · POST /api/admin/kill | circuit-breaker state, kill switch |

## Limitations (honest)

- Retrieval and fact extraction can miss information. The checks catch specific failures, such as missing pinned facts, referential queries,
  weak scores, or answers that say information is missing. They do not prove quality. Open-ended prose is reported as
  `not_evaluated`.
- Prompt-size numbers in the inspector are local heuristics. Only provider `usage_metadata` is "measured".
- Measured savings come only from `/api/compare` and `/api/benchmark`, which deliberately pay for a full-context baseline.
- In compare mode, embeddings and the history ledger for the canonical history are persisted as session prep (`arm=ingest`),
  because they are what chat would do anyway. Answers and current-message facts are never written to the history.
- Single instance. Per-session write serialisation and rate limiting are in-process.
- P1 items such as function-calling recall rounds and structured-data compaction, and all P2 items, are not implemented. `/api/recall` is ID lookup only.
- Small curated synthetic benchmark. It cannot establish universal quality parity.

## Tested models

`gemini-3.8-flash` (generation, thinking level LOW) and `gemini-embedding-2` (3072-dim), via Vertex AI on the `global`
endpoint. Prices come from the official Vertex AI pricing page, retrieved 2026-12-05 (`backend/pricing.json`). Gemini 3.8
Flash pricing is introductory and valid through 2026-12-31. The guard refuses calls after that date until the table is
updated.

## Verification status

See `reports/RELEASE_GATE.md`. The automated gate result as of commit `3d54fd4` is **NO-GO**:

- **Build:** PASS.
- **Privacy:** PASS.
- **Quality:** PASS on 2 live held-out cases.
- **Security:** NOT RUN, because the container image scan was blocked.
- **Coverage / Recovery:** NOT RUN, because only 2 live cases fit the remaining call budget.
- **Budget:** FAIL, with 96/100 generation calls used.
- **Efficiency:** FAIL. Net generation-token savings were −0.8% including one-time prep, on single-question cold starts
  over ~2k-token histories. Excluding prep they were +47.9%.

No deployment of the candidate has been made or approved.
