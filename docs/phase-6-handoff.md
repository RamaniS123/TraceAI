# Phase 6 final-delivery candidate

This document consolidates the implementation on the Phase 6 candidate branch and the evidence retained from earlier phases. It is not a release certification. Record the final commit after team review; do not substitute the candidate's commit for Render's actually deployed revision. The shared authority is the Teams 103/106 Phase 2 v1.1 agreement, the adopted project OpenAPI 0.4.2 and the Phase 4 profiles. The Phase 5 workload interpretation remains proposed. No shared interface semantics change in this candidate.

## 1. Delivery, specification and implementation (Q1–3)

TraceAI records synthetic AI-interaction events for developers, operators, auditors and classroom test teams. Authorized clients submit events, retrieve an interaction's chronological history and warnings, and generate audit reports with review and correction records. A narrowly authorized reset exists for isolated classroom data. The browser, HTTP API, hosted tester and PostgreSQL implement these workflows; TraceAI does not generate model outputs or certify regulatory compliance.

| Artifact | Location | Scope |
| --- | --- | --- |
| Shared specification / requirements | [Pod specification](pod-specification.md), [REQ/AC inventory](requirements.json) | Phase 2 v1.1, AC-01–11, REQ-01–14 |
| Interface and data contracts | [Project OpenAPI 0.4.2](../contracts/openapi.json), [event schema](../contracts/event.schema.json), [testing contract](testing-interface.openapi.yaml) | Five core operations plus independent tester/system interfaces |
| Models | [Architecture](architecture.md), [Phase 5 models](phase-5-models.md) | Deployment, dependencies, trust boundaries, workflow, state, data, warning/report projections |
| Design records | [Contract decisions](phase-3-contract.md), [records](phase-4-records.md), [reports](phase-4-reports.md), [Phase 5 security](phase-5-security-review.md) | Validation, append-only API semantics, correction links, deterministic snapshot projection, target approval |
| Build/operations | [Development](development.md), [deployment](deployment.md), [testing](testing.md), [Phase 6 runbook](phase-6-runbook.md) | Installation, migration, deployment, metrics, recovery and evidence |
| Source | [src/traceai](../src/traceai), [lockfiles](../requirements-runtime.lock), [CI](../.github/workflows/ci.yml) | Python 3.12 reference environment; FastAPI, Uvicorn, PostgreSQL 16, SQLAlchemy, psycopg, Alembic |

The existing models describe the current implementation: one events table, computed interaction state and reports, single web service and database dependency. The added health probe observes the existing public health route and timing/revision headers; it adds no runtime dependency, route, database schema, secret or deployment topology change. The older availability fault tree uses ten seconds for discussion; for Q7.2 use the one-second threshold below, derived from AC-10. Validate contract parity and migration consistency using the runbook before claiming final-release model consistency.

| Requirement | Candidate implementation status | Earlier supporting evidence / AC |
| --- | --- | --- |
| REQ-01 | Delivered: event validation and atomic receipt | AC-01, scenario 03–06, 11–22 |
| REQ-02 | Delivered: grouped interactions | AC-02, scenario 07, 08, 27, 28 |
| REQ-03 | Delivered: ordered timelines and warnings | AC-03, Phase 4 timeline profile |
| REQ-04 | Delivered: duplicate/conflict handling | AC-04, scenario 09–10 |
| REQ-05 | Delivered: review details | AC-05, Phase 4 records profile |
| REQ-06 | Delivered: audit report and exact JSON | AC-05, Phase 4 reports profile |
| REQ-07 | Delivered: validation and 64 KiB request cap | AC-01, exact 65,536/65,537-byte checks |
| REQ-08 | Delivered: storage failure reporting | AC-06, local storage failure/reconnect checks |
| REQ-09 | Delivered at API level; hosting retention unresolved | AC-07, links, rollback and restart evidence |
| REQ-10 | Delivered for authorized isolated dataset | AC-08, scenario 02, 25–26, 29–31 |
| REQ-11 | Delivered: bearer authentication | AC-09, missing/invalid/reset-token cases |
| REQ-12 | Delivered: safe error/log handling | AC-09, safety and log-canary checks |
| REQ-13 | Partial: local capacity/timing met, hosted/peer workload unverified | AC-10, Phase 5 capacity/performance results |
| REQ-14 | Delivered shared interface; final-release reciprocal evidence pending | AC-11, Nov 22 functional evidence, independent report fetch blocked |

Delivery statuses describe code and historical validation, not a new final-release test result. See the [machine-readable mapping](requirements.json) for exact check IDs and [Phase 5 limitations](phase-5-delivery.md) for scope changes and remaining gaps. The November 22 follow-up supersedes the earlier statement that fresh reverse evidence was absent, but does not establish a December/final-release run.

| Core operation | Requirements (operation inventory) | Main implementation | Conformance and state effects |
| --- | --- | --- | --- |
| POST /api/v1/events | REQ-01,04,05,07,08,11,12 | main.py, requests.py, schemas.py, events.py, corrections.py, auth.py | 201 stored / 200 exact duplicate; 400/401/409/413/422/503 failures; durable insert only on accepted event |
| GET /api/v1/interactions/{interactionId} | REQ-02,03,05,09,11,14 | main.py, events.py, timeline.py, auth.py | 200 ordered snapshot; 401/404/503; read-only |
| GET /api/v1/interactions/{interactionId}/report | REQ-05,06,09,11,14 | main.py, events.py, reports.py, timeline.py | 200 report; 401/404/503; read-only |
| POST /api/v1/test/reset | REQ-10,11,14 | main.py, auth.py, schemas.py, events.py | confirmed 200 empty dataset; 400/401/403/503; destructive only when explicitly enabled and authorized |
| GET /health | REQ-08,14 | main.py, db.py, timing.py | 200 healthy / 503 unhealthy; storage and migration readiness; read-only |

Module paths are under src/traceai. Response schemas and exact behavior are authoritative in 0.4.2, not this abbreviated table. Existing decision: corrections are separate linked records rather than overwriting events, as documented in Phase 4 records. No change to that design in this candidate.

## 2. Validation and deployment (Q4–6)

Use [Phase 6 runbook](phase-6-runbook.md) and the existing automated evaluator, testing interface and CI. Each AC maps to cases in requirements.json; AC-06 requires local injected storage failures and AC-10 requires separate capacity/workload tests, not merely HTTP health. The 126-case functional profile covers five operations and nine of eleven ACs; exercised coverage is not passed coverage or code coverage.

Retained evidence: [Phase 5 regression](phase-5-regression.md), [latest cross-team JSON](phase-5-cross-team-latest.json), [capacity](phase-5-capacity-results.json), [performance](phase-5-performance-results.json), [security](phase-5-security-results.json). These record their own revisions, dates and environments. The November 22 peer v0.5.0 forward suite passed 126/126; reverse peer-supplied JSON passed 130/130 and did not identify the target commit. Independent peer system-report retrieval was blocked (403). Hosted workload comparison remains unmeasured. No final-release results or peer same-team run are asserted here.

For Q4/Q5/Q6 closure record the final commit, environment, UTC date, command, pass/fail/skip counts, evidence file, and actual Render revision; compare the latter to the expected commit. Coordinate both peer suites against both independent services; record any unexecuted pair and blocker. Do not reset a shared dataset without explicit owner-approved window. The blueprint still targets main, not the candidate branch.

## 3. Reliability (Q7)

Boundary: browser/HTTP clients, hosting ingress, one FastAPI web process, required PostgreSQL and its private connection; external AI models are excluded because TraceAI only records events. The hosted tester is a separate workflow but shares process/database resources. Use [architecture](architecture.md) and [deployment](deployment.md) for topology.

| Mode | Effect | Detection | Existing or candidate mitigation | Severity / occurrence / detectability |
| --- | --- | --- | --- | --- |
| FM-01: database unavailable/expired or migration mismatch | health/storage operations fail; no accepted-event receipt | /health 503, safe application errors, provider dashboard | startup migration, connectivity/readiness checks, restore database from authorized backups | High / unknown provider lifetime / high during probes |
| FM-02: cold start or process crash | delayed/unavailable history/report, in-flight request may fail | public client timing, health failures, hosting logs | readiness gate; retry safe reads, exact event IDs for safe submission retries | High / plausible on free hosting, actual frequency unknown / high during probes |
| FM-03: DB lock or pool contention | slow request or 503; timeout may exceed one-second target | Server-Timing, provider DB metrics, safe failures | configured statement timeout, health probes; candidate load/admission controls | Medium-high / unmeasured on hosted deployment / medium without per-operation timing |
| FM-04: overlapping authorized resets | synthetic records removed, other test fails | test runner setup/cleanup and report mismatch | isolated dataset, serial coordinated reset windows | High for evidence integrity / unknown / medium; health can still be healthy |
| FM-05: network or DNS failure | client cannot reach service even if app is healthy | external probe network/timeout, provider health | retry reads with capped backoff, diagnose routing, coordinate approved connectivity | High / unknown / medium without external probe |

Priority: FM-01 can interrupt all record workflows and retention; FM-03 threatens AC-10 even with healthy storage; FM-04 can invalidate test evidence without a health failure. Severity describes this classroom system, not a calibrated production risk rating.

Representative request: authorized GET audit report for a known interaction; successful means correct 200 response within **1 second** of application entry to response-ready (AC-10/REQ-13; at least 95% of the proposed workload). The tree describes possible deadline failure for an individual request, not a prediction of the 95% metric.

```mermaid
flowchart TD
  T["The system cannot produce a successful response within 1 second"] --> G{OR}
  G --> A["Request unavailable or fails"]
  G --> B["Response-ready deadline exceeded"]
  G --> C["Incorrect report"]
  A --> O1{OR}
  O1 --> W["Web process unavailable"]
  O1 --> D["PostgreSQL unavailable"]
  O1 --> N["Ingress or connection failure"]
  B --> O2{OR}
  O2 --> Q["Worker or pool queue"]
  O2 --> L["Blocked or slow database query"]
  O2 --> P["Slow report projection"]
  C --> O3{OR}
  O3 --> E["Implementation defect"]
  O3 --> R["Record removed by reset"]
```

Network/ingress failure affects successful completion but is excluded from the measured ASGI response-ready interval; external user latency is separately measured. No independent service/database fallback exists, so individual paths combine with OR; using an AND gate for redundant components would falsely imply redundancy. A valid token and a previously existing interaction are assumed; reset can still remove data. Startup readiness and database timeouts are not guarantees of successful service within the threshold.

**Reliability decision:** FM-03 remains inadequately controlled because the default storage statement timeout is five seconds, above the one-second target, and does not cap total request time. Candidate treatment: bound concurrency and time budgets under a pod-agreed workload, allowing safe 503 rather than indefinite wait. This is not implemented; strict rejection may reduce throughput or cause more failed requests, so evaluate both correctness and latency at 1,000 requests/ten clients on an isolated dataset. This branch implements the read-only health probe, which verifies availability/revision and records application/client time but does not mitigate contention or substitute for load testing. Test suite simulates unhealthy HTTP responses, revision mismatch, redirection and unsafe body content.

## 4. Compliance and security (Q8–9)

The earlier [pod specification](pod-specification.md) identifies EU AI Act Article 12(1) record keeping and the requirements inventory records the Phase 1-related provisions. The team must reconcile these with the actual Phase 1 approved obligations and cite the authoritative regulation; this is not a legal determination. REQ-01–04,09 support event history/integrity, REQ-05/06 support review and audit evidence, REQ-11/12 support restricted access and safe errors. No independent legal compliance audit, real-user authorization model, retention certification or assessment of AI outputs is claimed.

Use the existing [architecture data-flow model](architecture.md) and [security review](phase-5-security-review.md). Threats include unauthenticated writes/reads (REQ-11, bearer controls), unauthorized reset (REQ-10/11, distinct reset token and opt-in), malformed or oversized bodies (REQ-07, validation and 64 KiB cap), credential leakage (REQ-12, safe errors/redacted logs and private env), tester destination abuse (approved origins/credential scoping), resource exhaustion (REQ-13, residual rate/admission and storage gaps). Match these controls to the safety/runner tests, capacity and reliability evidence; the read-only health probe retains only recognized health fields, validated header fields and fixed error codes. It does not authenticate, prove TLS policy for arbitrary external peers or test writes. Shared bearer access, public tester reset potential and plaintext peer HTTP remain residual risks, not fixed by monitoring.

## 5. GenAI and sign-off (Q10–11)

Phase 6 assistance: ChatGPT reviewed the repository and assignment, drafted this handoff and runbook, and created the health-probe code and tests. Local verification of the new probe is separate from full final-release CI; team members should inspect the code, compare the contract and results, record any corrections/rejections and accept only verified work. Each member must supply their actual earlier-phase use, human decisions, names and Purdue usernames. Cite stable source/commit references and provider documentation, Phase 1 obligations, shared specification and existing evidence with numbered references in the submitted report.

### Candidate contribution verification (December 6, 2026 EST / December 7 UTC)

New files only, Python 3.12.16 on Linux: `python -m unittest discover -s tests -p test_release_health.py -v` ran seven tests (7 passed, 0 failed, 0 skipped). `python -m compileall -q tools tests` passed for the new Python files. The tests used a local controlled HTTP server, not the deployed service. Full application/regression/contract validation, final deployed commit verification and reciprocal pod execution have not been rerun for this candidate.
