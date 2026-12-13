# Known limitations and deviations

The final list for the delivered system. It supersedes the Phase 5 list in
[phase-5-delivery.md](phase-5-delivery.md#known-limitations-and-next-actions); IDs
are kept so earlier references still resolve. Severity is for this classroom
deployment.

## Open limitations

| ID | Limitation | Affects | Severity | Workaround or next action |
|---|---|---|---|---|
| LIM-01 | Free-tier cold start delays the first response; there is no availability SLA | REQ-14 | Medium | Probe `GET /health` before demos and runs (`tools/check_release_health.py`) |
| LIM-02 | Reset clears the whole shared synthetic dataset; concurrent test runs interfere | REQ-10, 14 | Medium | One resetting session at a time; save reports first |
| LIM-03 | Tester sessions, reports and line-coverage counts are held in memory and lost on restart; bounded retention also expires or evicts old reports | REQ-14 | Medium | Download report JSON promptly; start a new session after a restart |
| LIM-04 | Performance not measured on Render or against the peer. The local 1,000-request profile passed, but the pod has not agreed the profile. | REQ-13 (AC-10) | Medium | Treat [local results](phase-5-performance-results.json) as supporting evidence only |
| LIM-05 | The browser may round very large numbers | REQ-06 | Low | Use the raw JSON or API for exact values |
| LIM-07 | Hosted database expiry and retention unknown; no backups or export schedule; no six-month retention (EU AI Act Art. 19 / 26(6)) | REQ-09 | **High** | Owner checks the Render dashboard, exports records and arranges continued hosting |
| LIM-08 | The public tester can trigger approved resets; no caller authentication. Process-local session expiry, setup-rate and admission limits reduce uncontrolled resource consumption but do not prevent an unauthorized caller | Security | **High** | Synthetic use only; restrict at ingress before any real data ([C-R1](cybersecurity-case.md)) |
| LIM-09 | An approved HTTP peer exposes bearer tokens in transit | Security | **High** | Require HTTPS peers ([C-R3](cybersecurity-case.md)) |
| LIM-10 | No user accounts, tenant-scoped authorization or cross-interaction search; the API token grants access to all records | REQ-11 | Medium | Not for multi-tenant use |
| LIM-12 | The 5 s database statement timeout exceeds the 1 s latency target and does not cap total request time (runbook FM-03) | REQ-13 | Medium | Candidate fix: concurrency and time budgets with a safe 503. Not implemented. |
| LIM-13 | Own-team model coverage evaluates 17/20 phase6-design-v1 requirements; storage/commit failure, exact storage precision and process restart need local evidence | Testing | Low | Covered by PostgreSQL integration tests instead (AC-06) |
| LIM-14 | Coverage observes process-wide traffic since setup; reads are non-destructive; project requests do not identify a session | Testing | Low | An admitted handoff or expired lease seals prior counts. Setup rejects in-flight traffic and unreported active leases; callers must not resume an old suite after handoff. Pre-setup imports are excluded. |
| LIM-15 | Render resource limits (memory, CPU, database size and connections) not recorded; runbook items L-01 to L-09 | Operations | Medium | Render owner to fill these in from the dashboard |
| LIM-16 | No cryptographic tamper evidence; integrity relies on API immutability and a trusted database operator | REQ-09 | Medium | Hash-chained or signed records |

## Resolved since Phase 5

| ID | Was | Resolution |
|---|---|---|
| LIM-06 | Own code coverage reported as `null` | Implemented: observed line counts with frozen session snapshots ([testing interface](testing-interface.md)). Final deployed counts still require verification. |
| LIM-11 | Fresh reverse cross-team run blocked | On Nov 22, 2026, Team 103 tested us 130/130 and we tested Team 103 126/126 ([evidence](evidence/)). A final-version rerun is still required after deployment. |
| — | Tester omitted `coverage.model` (course report format v2) | Own-team only: versioned [design requirements and mapping](phase-6-design-requirements.md); omitted cross-team |
| — | No static analysis or dependency audit | CI runs `ruff`, `bandit` and `pip-audit`; two vulnerable dependencies were bumped |

## Deviations from the specification

| Specification source | Deviation | Reason and status |
|---|---|---|
| Earlier model PDF (Phase 2 Section 3.2) | Field names, size limit, event types, status names, duplicate handling and warning rules differ | The adopted OpenAPI 0.4.2 is the baseline. Full mapping in the [model reconciliation](phase-5-models.md#reconciliation-with-the-earlier-model-pdf). |
| Earlier model PDF | No user-input, final-decision or multiplicity warnings; warnings are in traversal order rather than alphabetical | Not adopted by the pod contract |
| AC-10 (capacity and performance) | Verified locally only, not on hosted or peer deployments | LIM-04 and LIM-12 |
| Art. 19 retention (Phase 1 obligations) | Not implemented | LIM-07 |

There is no deviation from the shared project API (OpenAPI 0.4.2): the
cross-team suites pass in both directions. The testing interface spec is 1.4.0 and follows the supplied own/cross-team
coverage rules, non-destructive system reports, exact setup problem forwarding
and serial session admission. These changes still need final deployed verification.
