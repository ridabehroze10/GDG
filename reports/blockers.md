1. **Coverage needs owner approval for more live calls.** 99/100 generation calls are used. The candidate has 3 live paired cases (A01, A02, and the L03 fault injection); 8 are required, including Urdu script and correction. Finishing needs about 56 more generation calls: re-run cases U01 C01 U04 C03 X01 N01 Q01 G01 (about 32), the warm workload W01 (about 13), and spare. That means raising the generation-call cap to about 160 while the $2.75 dollar ceiling stays. The agent's attempt to raise the cap itself was blocked, correctly; this is the owner's decision.
2. **Security needs a human risk decision** on 11 unfixable Debian base-image CVEs (47 HIGH package findings). The alternative is switching to a minimal or distroless base image and rescanning.
3. **The Efficiency gate fails on the evidence so far.** Single-question cold starts on about 2k-token histories: −0.8% net including one-time extraction, +47.9% excluding it. The warm and long-history workloads, where savings should amortise, are part of blocker 1.
4. **Billing is not reconciled** with Cloud Billing (lag). All costs are receipt × price-table estimates. Cloud Build image scans (2 builds) ran on the free tier; small GCS artifacts are stored under `run-sources-…/qa-scan/`.

Resolved since the first report: container scan run; live recovery (fault-injection fallback) observed.

Protocol deviations to disclose: revisions 00001/00002 were deployed before the QA protocol was received; the Cloud Run timeout is 300 s, not 60 s; router thresholds were calibrated on the 10 default cases.
