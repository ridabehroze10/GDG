### Remediated during this audit (commit 3d54fd4, each covered by a test)

| ID | Finding (pre-audit 7a08402) | Severity | Fix | Test |
|---|---|---|---|---|
| F4 | Any authenticated key could run paid `/api/compare`, `/api/benchmark`, read `/api/budget`, trip the kill switch | High | Operator-only dependency (primary `APP_API_KEY` tenant = sole operator; `APP_TENANT_KEYS` tenants are non-operators) | SEC14 |
| F2 | Chat/compare wrote the user turn before the budget check; Firestore budget-read failure was not fail-closed at request level | Medium | `preflight_budget()` inside the session lock before any write; store errors → 503 `budget_store_unavailable` | SEC09, SEC16 |
| — | Session IDs reached Firestore paths unvalidated (`/` path segments) | Medium | Strict lowercase-UUID check before any repository access | SEC05 |
| — | 422 responses echoed request input (private text; malformed Unicode crashed the encoder → 500) | Medium | Custom validation handler returns field locations/messages only | SEC05, SEC10 |
| — | Compare idempotency records survived session deletion | Low | Session-bound request scopes stored under the session document | SEC12 |
| F3 | Unpaired surrogates accepted into the vault | Low | Vault rejects non-encodable text | SEC05 |
| F5 | Unbounded message length / append batch / pagination | Low | Schema bounds (20k chars, 200 turns, limit 1–200, offset ≥ 0) | SEC06 |
| F6 | Provider error strings could include the project path | Low | `projects/<redacted>` | SEC10 |
| F1 | Bandit HIGH B324 (sha1 for non-security cache key) | Low (FP) | `usedforsecurity=False` | bandit |

### Residual risks (not fixed; require a decision)

1. **Deployed service is NOT the candidate.** Revisions `tokenequity-00001-lb8` and `tokenequity-00002-dlr` predate every fix above and run with `APP_LIVE_ENABLED=true`. The service is private (no `allUsers` invoker binding; IAM required), which limits exposure to project principals holding the app key. Recommendation: set `APP_LIVE_ENABLED=false` on the deployed service or keep it private and unused until an approved candidate is deployed.
2. **Container image scan: RUN.** The local disk had no room and Docker was unavailable, so the exact Dockerfile was built in Cloud Build (`scripts/cloudbuild-scan.yaml`, no push, no deploy) and scanned with Trivy 0.77.0 (DB 2026-12-05).
   - Before hardening (commit 3d54fd4): 0 CRITICAL, 59 HIGH (12 fixable).
   - Fixed in 2211284: Debian security upgrade (openssl 3.5.10, zstd); pip removed from the runtime image, which also removed its vendored msgpack 1.1.2, urllib3 2.7.0 and setuptools 70.3.0.
   - After hardening (image `sha256:ccd0b4a7…`): 0 CRITICAL, **0 fixable HIGH**, 47 HIGH from 11 Debian CVEs with no upstream fix; 0 secrets. Assessed not reachable (see `risk_acceptance.TEMPLATE.json`). They block release until a human signs `reports/risk_acceptance.json`.
   - Trivy Dockerfile config scan: 1 LOW (no HEALTHCHECK).
   - Gitleaks false positive: the python base image's public `GPG_KEY` fingerprint appears inside the Trivy report. Allowlisted by fingerprint in `.gitleaksignore`.
3. **Default compute service account holds `roles/editor`** (project default, used by source-based Cloud Build deploys). Not the runtime identity (runtime SA has only `aiplatform.user`, `datastore.user`, and `secretAccessor` on the single secret; no user-managed keys). Recommendation: dedicated least-privilege build SA. Not changed without approval.
4. **Auth model is static shared API keys** (no expiry, no per-user identity). SEC01's "expired credentials" case is therefore not applicable to this MVP; rotation is via new Secret Manager versions. Adequate only for private judge access.
5. **Prompt injection:** no tools/function-calling are exposed and stored history is sent only as user-role untrusted data, so injected text cannot trigger actions or cross-session reads (SEC04, mocked). The model can still *repeat* injected text in its answer; no live adversarial injection run was performed.
6. Rate limiting is in-process per instance (mitigated by `maxScale=1`, concurrency 2). Cloud Run request timeout is 300 s (spec asked 60 s) because cold-start optimized requests took ~30–45 s live.
7. Three `react/set-state-in-effect` lint suppressions (standard async fetch-on-change effects), each annotated in source.

Bandit LOW findings reviewed: B110 (optional dotenv import; best-effort cleanup), B404 (subprocess import used only for `git rev-parse/status` with fixed argv in benchmark metadata), B105 false positive (`"token_counting"` dictionary key).
