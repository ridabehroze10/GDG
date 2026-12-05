**Resolved:** Coverage (15 live paired cases on the candidate), Recovery (live fault-injection fallback), container scan (Cloud Build image; the deployed image rescanned with the same result), and the call budget (owner raised the cap to 160 for local runs).

**Owner decisions recorded:** `budget_approval.json` (generation cap 160, $2.75 unchanged) and `risk_acceptance.json` (11 unfixable Debian CVEs, expires 2027-01-04).

**Deployment record:**
- The owner explicitly requested deployment while the gate was still NO-GO, before the coverage run finished.
- Revision `tokenequity-rc-2211284` was deployed privately (IAM required; no public invoker). Image `sha256:8cf97501…` was rebuilt from source and Trivy-rescanned: 0 fixable HIGH/CRITICAL, 0 secrets.
- API key rotated: new secret version 2 in use; old version 1 disabled by the owner. The local copy is kept outside the repo in `~/.config/tokenequity/api_key` (mode 600), not in `backend/.env`.
- Post-deploy smoke checks: no Google identity → 403; no or wrong app key → 401; correct key → 200; Firestore ok; cloud admin resume → 403.
- Owner-approved for presentation: deployed cap raised to 250 generation calls (revision `tokenequity-00004-9cq`, $2.75 unchanged), and **public URL enabled** (`allUsers` invoker; the app API key is still required for all API calls). See `public_access_approval.json`. Public checks: page 200; API without or with a wrong key 401; live chat with the key OK.

**Caveats that PASS marks do not show:**
- Efficiency passes only narrowly: +2.68% weighted net generation tokens including all one-time prep (10 cold cases, 6 of them negative).
- **Estimated cost was higher with the optimizer in every workload class measured:** cold start −72% (8 cases in the latest run); warm 4-question session −53%.
- Warm sessions reach about +21–29% token savings per question after setup, but the one-time setup (−84% on the first question) is not recovered within 4 questions.
- Optimized latency median is about 30 s, versus about 7 s for full context.
- 1 unknown-usage call (a timeout in the last-N comparison arm on C03). It is not part of any savings claim, but its reservation counts as possible spend.
- Single run per case on synthetic fixtures; descriptive evidence only.
- Billing not yet reconciled with Cloud Billing.

Protocol deviations: revisions 00001/00002 were deployed before the QA protocol was received; Cloud Run timeout is 300 s, not 60 s; router thresholds were calibrated on the 10 default cases.
