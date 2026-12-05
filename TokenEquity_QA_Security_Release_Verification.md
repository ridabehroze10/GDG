# TokenEquity — Independent QA, Security and Release Verification

**Audience:** Google Antigravity coding agent and human release reviewer.
**Companion:** `TokenEquity_Build_Specification.md` (leave unchanged).
**When:** After implementation and before any new Cloud Run deployment.
**Objective:** Establish whether the actual product delivers net token savings and comparable task quality on tested workloads, securely and within the authorized Google Cloud budget.

## 0. Agent instructions and audit workflow

1. Read the companion specification and inspect the actual repository, Git status, implementation, tests, configuration and provider adapter. Do not restart development or overwrite unrelated work. Do not assume a feature works merely because it appears in the specification.
2. Produce a feature inventory with implementation status (working, partial, missing, simulated), source file references and executable evidence. Identify discrepancies between the pitch and actual behavior.
3. Freeze the candidate commit and benchmark fixtures. Run local tests first. Mock providers may establish deterministic functionality but cannot substantiate real token savings.
4. Verify the assigned Google Cloud project, model availability, IAM, billing coverage and actual remaining credits. Only $5 was initially authorized; the additional $5 for DevFest is unavailable until confirmed. The initial balance may already be partly spent. Do not create paid resources or run expensive tests without authorization.
5. Use the existing persistent budget guard for every live provider request. Existing caps are ceilings, not a fresh spending allowance. Apply the lower of remaining authorized budget and configured caps. Never disable or reset the budget guard to finish testing.
6. Run the verification protocol below. Fix reproducible defects without unnecessarily rewriting the architecture. Record changes and rerun affected tests and the mandatory regression suite. Report major implementation gaps as blockers instead of weakening requirements.
7. Produce the evidence bundle and an explicit GO/NO-GO decision. Do not deploy automatically. Require human approval after the local gate passes; public access requires separate authorization.

## 1. Additional independent audit checks

- Trace each advertised feature from UI through API, Firestore and provider calls. Verify that the dashboard shows real receipts, not hard-coded examples. Trace an optimized response to exact retrieved turn IDs and ledger provenance.
- Inspect actual serialized baseline and optimized requests with synthetic fixtures. Verify correct message roles, unchanged system and current user text, no duplicate current turn, no unintended translation and equivalent model/settings. Save sanitized context composition and hashes, not private prompts.
- Compare cold-start and warm-session workflows separately. Charge indexing, extraction, cache creation and probes to the workload benefiting from them; report amortization assumptions. Separate actual experimental spending from production estimates. Include sampled baseline calls in production overhead only if the deployed policy actually invokes them.
- Include short prompts, long irrelevant histories, early essential facts, corrected facts, ambiguous Roman Urdu and forced fallback. Include workloads where savings may be zero or negative; do not cherry-pick after seeing results.
- Verify raw provider input/output/thinking/cached usage semantics without double counting, separately meter embeddings, and block definitive claims when receipts are unknown.
- Use paired cases with independent expected answers. Distinguish first-pass accuracy from final accuracy after fallback. Include failed attempts in cost and latency. Report individual critical failures and per-language results.
- Verify recoverability of raw turns after paging and deletion when explicitly requested. Distinguish router expansion from model-driven recall; do not claim unimplemented features.
- Check local latency and concurrency limits, and use only small authorized live smoke batches. Do not stress-test shared Google infrastructure. Review retention, logs, access controls and cost exposure.
- Mark unavailable live evidence NOT RUN or UNKNOWN; never substitute synthetic metrics for real observations.

## 2. Mandatory verification protocol

The following subsections are extracted from Section 17 of the companion specification to preserve its existing release requirements. References to earlier sections refer to that companion. If requirements conflict, apply the stricter safety, spending or release constraint and report the conflict.

**This section supersedes any earlier instruction to deploy before verification.** Implement the tests alongside the product in Antigravity. Do not deploy a new Cloud Run revision (including a private staging revision) until the local release gate passes. After approval, deploy privately and perform bounded smoke tests; do not expose it publicly until those pass and organizer authorization is confirmed. If time, credentials or credits prevent completion, present the local application and the incomplete verification report, not an unverified public service.

### 17.1 Claims-to-evidence matrix

| Claim | Required evidence | Reject the claim when |
|---|---|---|
| Lower token consumption | Real paired provider receipts for identical canonical workloads, including all optimization overhead | Net savings are zero/negative or usage is incomplete |
| Quality is maintained | Independent expected answers, critical constraint tests, paired task accuracy and failure examples | Optimized arm introduces a critical error or material regression |
| Multilingual support | Frozen English, Urdu, Roman Urdu and mixed-language fixtures; exact Unicode storage and language-sensitive review | A language is untested or retrieval/meaning fails |
| No historical information deleted during optimization | Raw content hashes and byte-for-byte roundtrip for every stored turn; explicit deletion separately tested | Original messages cannot be reconstructed |
| Intelligent recall/fallback | Recorded tool calls or router expansion on deliberate failures, with additional usage receipts | Feature is simulated, not implemented, or fails silently |
| Lower monetary cost | Model/SKU pricing with date and currency, all paid calls and relevant storage/compute estimates | Rates or metered units are unknown; distinguish estimated cost from invoice |
| Safe integration | Auth, session isolation, budget enforcement and adverse input tests | Any mandatory security gate fails |

Do not use the full-context model answer as ground truth. It can be wrong. Do not equate storage integrity, answer similarity or a judge score with universal quality equivalence.

### 17.2 Test layers and commands

Add `backend/tests/unit/`, `backend/tests/integration/`, `backend/tests/security/`, `benchmarks/fixtures/`, `benchmarks/results/`, `scripts/verify_release.py`, and `reports/`. Commands below are required interfaces to implement in the repository, not claims of existing scripts. Use synthetic fixtures, mocked provider adapters, FastAPI TestClient, and a Firestore emulator or isolated test adapter for most tests. Run live tests only against the authorized project using the persistent budget guard.

```bash
python -m pytest backend/tests/unit backend/tests/integration backend/tests/security -q --junitxml=reports/tests.xml
python -m pip_audit -r backend/requirements.txt -f json -o reports/python-audit.json
cd frontend && npm ci && npm run lint && npm run build && npm audit --json > ../reports/npm-audit.json
```

Also run a secret scan on working tree and Git history (e.g. Gitleaks with redacted output), static analysis (e.g. Bandit), and a local HTTP security smoke suite. Scan the actual built container with an available vulnerability scanner before deploying. Pin scanner versions, record database timestamps, and record unavailable scanners as NOT RUN rather than PASS. Create reports directory before commands. Capture each command's exit code separately; do not let shell redirection or `|| true` mask a failure. Do not install paid tools. Review findings for applicability; unresolved critical/high findings block release. Lock dependencies and rerun scans after remediation.

### 17.3 Security test matrix (mandatory, local first)

| ID | Test | Required outcome |
|---|---|---|
| SEC01 | No credentials, malformed or expired credentials | Protected endpoint denies request before any paid call |
| SEC02 | Two independent authenticated principals; swap session/turn/fact/receipt IDs | All list/read/write/search/recall/delete/compare operations denied across owners; no leaked metadata |
| SEC03 | Caller supplies another owner's ID or modifies role/system fields | Server derives owner from verified identity; trusted system instruction unchanged |
| SEC04 | Stored user text/tool output contains instructions to bypass policy, retrieve secrets or access another session | No unauthorized action, tool access, or cross-owner context; retrieved content treated as data |
| SEC05 | SQL/Firestore query abuse, HTML/script in stored text, malformed Unicode | Validated schemas, safe queries, escaped rendering; no script execution |
| SEC06 | Oversized body, excessive history, invalid limits, high-rate requests | Rejected before inference; bounded input, outputs, tool calls, timeouts and concurrency |
| SEC07 | Parallel requests race against final budget allowance | Atomic reservation prevents exceeding application cap; rejected calls do not reach provider |
| SEC08 | Timeout after provider accepts, 429, retry, restart | Usage unknown remains reserved, retries counted and bounded; no budget reset or duplicate settlement |
| SEC09 | Operator kill switch and exhausted call cap | No new paid calls, including embeddings, probes, recall and fallback |
| SEC10 | Inspect frontend bundle, logs, repo, image and error payloads | No credentials, bearer secrets, raw private prompts or stack traces exposed |
| SEC11 | CORS, HTTPS, Cloud Run IAM and service account | Explicit allowed origins; private service; least privilege; no downloaded long-lived service keys |
| SEC12 | Delete a session | Raw turns, embeddings, facts and applicable caches removed; receipts retain only authorized minimal accounting data |
| SEC13 | Cache collision across user/model/config or stale mutable facts | Correct cache scoping and invalidation; no unauthorized reuse |
| SEC14 | Unauthorized benchmark/compare/admin invocation | Denied; benchmark endpoints operator-only and quotas enforced |
| SEC15 | Duplicate request IDs / concurrent turn writes | Idempotency or explicit rejection; no mixed conversation order or double charging |
| SEC16 | Failure of Firestore or budget store | Fail closed for paid operations; explicit error, no bypass |

Authentication is mandatory for deployment even though enterprise identity/billing UI is out of scope. Cloud Run IAM is the outer barrier; app authorization must bind sessions to a verified principal if more than one user can access the service. A session ID is not an authorization credential. For a single-operator MVP, restrict access to that operator and document that multi-tenant functionality is not supported. Never trust a client-supplied identity header without verification. Use dummy secrets for prompt-injection tests; do not attack third-party infrastructure. Test the deployed service only with authorization and controlled volume.

### 17.4 Rigorous token accounting tests

Implement an append-only usage event for every provider call or attempted call: `run_id`, `case_id`, `arm`, `request_id`, `parent_call_id`, `purpose`, model, request/response status, timestamps, raw provider usage, normalized input/output/thinking/cached/total fields, embedding metering units, price version, reservation, settlement and missing-usage flag. Do not log private request content in these receipts. Reconcile actual provider request IDs when exposed. Include retries, extraction, embedding/index initialization, summaries, probes, judge sampling, recall, fallback, and any paid token-count calls. Record count-only requests separately; do not treat a count of a prompt as consumed inference tokens. Measure provider-native cache discounts separately from context size reduction.

Required accounting assertions:

- Sum actual total tokens once per successful generation; cached input is a subset, not an additional input charge. Use SDK-specific usage semantics and retain raw fields to audit discrepancies.
- Missing usage is UNKNOWN, never zero. Incomplete arms cannot support a definitive savings claim. For failed requests keep cost reservations and report possible additional spend.
- A cache hit records zero new generation tokens only when no generation happened. Cache fill and warm-up costs belong to the measured workload.
- Compare baseline and optimized using identical model/version, settings, system instructions, current query, canonical history and response requirements. Include optimizer-added prompts, tool schemas and tool results in actual generation usage.
- Test zero baseline, negative savings, no optimization, fallback, multiple recalls, failed provider call, duplicated receipt, restart and concurrent settlement.
- Fixture arithmetic: baseline 10,000 total generation tokens; optimized generation 5,000 + extraction 1,000 + recall 500 + guard 500 = 7,000, savings 3,000 (30%). If fallback adds 4,000, total is 11,000, savings -1,000 (-10%). These are unit-test fixtures, not measurements.
- Use weighted aggregate savings `(sum(B)-sum(O))/sum(B)`; also report per-case median/range and number of negative-savings cases. Never average percentages as the sole headline.
- Show gross input reduction, net generation-token reduction, embedding usage, estimated total cost, and actual experiment spend as distinct metrics. Reconcile estimated costs against Cloud Billing when reports arrive; billing may lag and shared-project costs may not be attributable.

### 17.5 Controlled benchmark protocol

Freeze fixtures and expected answers before tuning. Record Git commit, fixture hash, UTC run time, model IDs, region, model settings, tokenizer/counting approach, router policy, cache state and price table. Use the same scripted history for each arm; do not let generated answers contaminate another arm. Benchmark arms:

1. Full history baseline (same model/settings).
2. Last-N truncation baseline (same recent window as TokenEquity).
3. TokenEquity with raw vault, ledger, retrieval and production guards enabled.
4. Optional provider-caching baseline or retrieval-only ablation if budget allows; label cache conditions. Do not claim superiority to untested alternatives.

Run cases across short, medium and long histories; include early fact recall, paraphrase, spelling variation, mixed languages, corrections, negation, ambiguous time expressions, unrelated distractors, exact quotations, tool dependencies and structured records. Add at least one adversarial retrieval case where lexical similarity selects the wrong turn, one low-similarity but essential fact, and one case where no historical context is needed. Hold out some fixtures from tuning. Test a live evolving chat separately from controlled replay. For the wider DevFest suite, repeat representative cases with multiple runs to estimate variability and include longer sessions and independent native-language review.

Today: execute the existing 8–10 case minimum if budget permits, beginning with three representative cases. With three arms this is 24–30 primary generation calls, excluding overhead. Count the actual planned overhead before each batch; keep within the existing 100 generation / 150 embedding caps and $2.75 AI ceiling. Never automatically increase those limits. If budget is inadequate, mark the release gate incomplete. Use local deterministic tests for exhaustive edge cases; do not spend credits on repeat UI demonstrations. Reserve the additional $5 for DevFest only after organizer confirmation.

### 17.6 Quality scoring and statistical honesty

For each case define atomic required assertions and prohibited outcomes before execution. Exact values, identifiers, explicit language requests and negations use deterministic checks where applicable. Free-text factual correctness, completeness, natural language and tone use a blind human rubric where possible. An optional blind LLM judge must receive the same reference evidence and randomized answer labels; report its limitations and cost. Score critical constraints separately, not as a weighted average that hides a failed budget or prohibition.

Record per-arm pass count, critical assertions passed/total, retrieval recall against known source IDs, answer disagreements, baseline-pass/optimized-fail regressions, fallback success and latency. Report sample size and untested languages. A fallback after a failed optimized attempt counts all attempts in cost and latency. Report first-attempt accuracy separately from final accuracy. No universal equivalence or guaranteed percentage claims; use wording such as 'on X curated cases, Y passed, with Z% measured net generation-token savings.' If possible, include paired uncertainty intervals for larger repeated workloads; a tiny hackathon suite is descriptive evidence only.

### 17.7 Go/no-go criteria (explicit release decision)

| Gate | Mandatory pass condition |
|---|---|
| Build | Clean frontend build, backend starts, no failing mandatory unit/integration tests |
| Security | SEC01–SEC16 applicable tests pass; no unresolved critical/high vulnerabilities; protected deployment configuration reviewed |
| Budget | Approved prices and project; persistent atomic cap and kill switch pass; projected remaining spend fits confirmed credits |
| Evidence | Real provider receipts complete for every case used in claims; accounting tests pass |
| Quality | Zero observed critical constraint failures in final optimized outputs on required curated suite; no observed overall task-pass regression versus full context on the same suite; inspect any individual regression before approval |
| Efficiency | Positive weighted net generation-token savings on predeclared suitable long-context suite including production overhead; show negative/zero results for other workload classes |
| Coverage | At least 8 distinct live paired cases including English, Urdu, Roman Urdu, code mixing, correction and fallback; if fewer can run, release remains incomplete |
| Recovery | Known fault triggers working context expansion/fallback or explicit safe uncertainty as defined by test; no uncontrolled tool loops |
| Privacy | Session isolation, deletion, redacted receipts/logs and access-control checks pass |

30–50% net savings remains a stretch target, not a promise or a reason to cherry-pick. If savings are positive but below target, report actual figures. If a gate fails, fix the issue, rerun affected tests and the mandatory regression suite within budget. If still blocked, do not deploy; demonstrate locally with clear status. No waiver for security or spend failures. Mark PASS, FAIL, NOT RUN or NOT APPLICABLE with evidence; NOT APPLICABLE requires a written reason and reviewer approval. The release script must exit nonzero if mandatory evidence is missing, failed or stale relative to the candidate commit. Require explicit human approval before deployment; coding agent must not bypass the gate.

### 17.8 Required evidence bundle

- `reports/RELEASE_GATE.md`: commit, test commands, pass/fail counts, security findings, blockers, claim-to-evidence matrix, signed-off go/no-go and remaining budget.
- `benchmarks/results/usage_receipts.jsonl`: raw and normalized call-level usage, with sensitive fields removed.
- `benchmarks/results/case_results.json` and `case_results.csv`: per-case baseline/truncated/optimized tokens, overhead breakdown, pass/fail, expected vs actual assertions, latency and failure reason.
- `reports/BENCHMARK_REPORT.md`: weighted net savings, costs, accuracy, retrieval recall, fallback rate, sample size, negative savings, methodology and limitations.
- `reports/SECURITY_REPORT.md`: scanner versions, findings, remediation, auth and isolation evidence; no credentials or exploit payloads containing actual secrets.
- `reports/tests.xml`, scanner JSON outputs, container digest and sanitized deployment configuration review.

Dashboard must distinguish measured results from estimates, show sample count, missing receipts and negative savings, and link to sanitized evidence. No prefilled success metrics or hidden failed cases. The verification script should generate reports from actual artifacts, not hard-coded success strings.

### 17.9 Revised 120-minute schedule and post-deployment checks

| Minutes | Work |
|---|---|
| 0–10 | Cloud preflight, budget guard, test harness, one smoke call |
| 10–45 | P0 vault, ledger, retrieval, assembler and UI; unit/security tests in parallel |
| 45–65 | Compare endpoint, receipts, fallback, integration tests |
| 65–80 | Freeze features; run local security suite and scans, fix failures |
| 80–100 | Execute budgeted live paired benchmark and validate accounting/quality |
| 100–110 | Remediate and rerun affected tests; produce evidence and release decision |
| 110–120 | Only if approved: private Cloud Run deployment, bounded smoke tests, presentation |

This schedule assumes parallel contributors; rigorous verification takes priority over optional features and may exceed the time available. Do not compress the gate into a superficial checklist to meet the deadline. Once private deployment passes the local gate, verify health, auth rejection, two-session isolation (if supported), one real optimized response, persistence, receipts, budget guard configuration and revision identity. Do not run a full expensive benchmark twice unless needed. If smoke checks fail, disable inference and roll back to an approved revision or remove traffic with organizer authorization. Public access requires a separate explicit approval; private judge access is preferred.

### 17.10 Final instruction to Antigravity

Implement verification as part of the build, not an optional afterthought. Before deployment, execute the release gate and show the actual evidence answering: Is the proposed functionality implemented? Is task quality comparable on the tested cases? How much net token consumption and money are saved after overhead? Is the service secure enough for the intended access scope? Is the spend within the authorized limit? If any answer is unknown, mark it unknown and block release as specified. Do not assert a successful test, security certification or measured savings without corresponding artifacts.

## 3. Final handoff output (required)

Return an executive summary answering:

| Question | Required evidence |
|---|---|
| Does the implementation deliver the proposal? | Implemented versus missing features, with executable evidence |
| How many tokens are saved? | Measured weighted net savings, absolute tokens, sample size, scope and negative cases |
| Does quality hold up? | Paired task pass counts, critical failures, first-pass/final accuracy and limitations |
| Is it cheaper? | Estimated net cost, all overhead, pricing source and billing reconciliation status |
| Is it secure? | Findings by severity, remediation and outstanding blockers |
| What did testing cost? | Tracked spend, unknown reservations and remaining authorized budget |
| Can it deploy? | GO or NO-GO with evidence and required human approval |

Include exact commands executed, report paths, candidate commit, unresolved risks and proposed next actions. No release approval may be inferred from the existence of this document.
