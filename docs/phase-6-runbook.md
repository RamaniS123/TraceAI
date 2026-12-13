# Phase 6 operational and release-evidence runbook

This supplements [development](development.md), [deployment](deployment.md) and [testing](testing.md). Do not expose tokens, database URLs, actual event contents or logs containing credentials. Use synthetic data only.

## Read-only health and release monitoring

The new tool requires Python 3.11+ and no third-party dependencies. From the repository root in PowerShell:

```powershell
python tools/check_release_health.py --base-url http://127.0.0.1:8000 --samples 5 --report reports/local-release-health.json
```

For the hosted service, once the owner has deployed the final commit:

```powershell
$revision = git rev-parse HEAD
python tools/check_release_health.py --base-url https://traceai-zm1t.onrender.com --expected-revision $revision --samples 5 --report reports/render-release-health.json
```

The script only issues GET /health; it does not send credentials, reset data, follow redirects, write events or query a provider dashboard. It checks the exact health body, status, OpenAPI contract header and optional expected full commit header. A mismatch, malformed response or failed probe returns exit 1; invalid configuration or unwritable output returns exit 2. A successful local run without an expected revision does not establish release identity. For Render, capture the expected commit and compare with the observed header; never claim the branch deployed merely because it was pushed.

| Signal | Measurement / interpretation |
| --- | --- |
| Customer-facing availability | healthyResponsePercent for this bounded sample of GET /health; not monthly uptime/SLA |
| Customer-visible latency | clientP95Ms, includes network and reading the health response; nearest rank, includes failed probes |
| Internal application response-ready time | applicationP95Ms, from Server-Timing traceai_app; includes routing/DB waits but excludes external network and pre-ASGI queue |
| Storage readiness | health.storage and HTTP 200/503; checks table/migration availability, not write permission or retention |
| Release identity | X-TraceAI-Revision and X-TraceAI-Contract; report verified only when all probes meet expected full revision and contract |
| Internal CPU, memory, DB connections, storage and logs | Render dashboard/database metrics and service logs; actual availability and thresholds depend on active plan |

Missing timing headers are counted separately (applicationTimingSamples); no value is invented. The short sequential check is not a workload benchmark. Investigate 503 using database availability and migration status; inspect provider logs for startup errors and dashboard memory/storage/network constraints; contact the service owner rather than printing credentials. Preserve the JSON report and record the UTC time, commit, target and environment. Configure scheduled monitoring/alerts only if the team actually owns and authorizes that hosting capacity.

## Final candidate validation

Use the existing CI workflow on a pull request or run it manually on the candidate branch; do not mark any stage passed until the resulting artifact exists. The CI workflow tests a disposable PostgreSQL 16 database and uploads JUnit and API reports. Record its exact commit and run URL. Windows PowerShell local static checks, with the existing environment active:

```powershell
git rev-parse HEAD
python -m pip check
python -m compileall -q src tools tests
python tools/validate_contract.py
python -m unittest discover -s tests -p test_release_health.py -v
```

The compile check detects Python syntax errors, not all semantic bugs or vulnerabilities. Contract validator checks JSON schema and fixtures. Dependency compatibility is not a CVE scan. Record actual outcomes; using a static tool is not evidence that findings are absent.

For the full regression, use a separately created and migrated database ending in _test, as in development.md; set TRACEAI_TEST_DATABASE_URL and keep benchmark, local development and production data separate. Run:

```powershell
python -m pytest -q --junitxml=reports/phase6-pytest.xml
```

Use the independent evaluator (requirements-api-tests.txt, no application code required) on an explicitly authorized isolated synthetic test service. Obtain TRACEAI_API_TOKEN and TRACEAI_RESET_TOKEN from the service owner through the course-approved private channel; store them in an ignored private env file. The reset token must differ from the API token. Coordinate the test window with the owner: this suite destroys target test records.

```powershell
python -m pip install -r requirements-api-tests.txt
python tools/run_phase3_api_tests.py --base-url https://traceai-zm1t.onrender.com --env-file .env.render --phase4-reports --allow-test-reset --wait-seconds 60 --report reports/phase6-api.json
python tools/phase_status.py reports/phase6-api.json --label "Final release" --output reports/phase6-status.txt
```

Change the origin and private credential file for the peer service, subject to the independent runner's HTTPS requirement and owner authorization. Use the hosted testing interface (see testing-interface.md) when necessary for the approved peer profile. Check its setup/run/tester report/system report results independently. Do not claim a completed exchange if a stage is blocked. Result format and exit codes are documented in testing.md; the independent 126-check profile uses passed/failed/unrun counts. The final report must include skips/unrun distinctly and note incomplete AC coverage. Use the isolated capacity/performance recipes in phase-5-capacity.md and phase-5-performance.md, not the shared classroom data.

## Deployment resource inventory (Q5.2–5.3)

Source: render.yaml requests one free Docker web service and one free PostgreSQL 16 database; active plan, quota/retention, limits, renewal dates and billing are **not confirmed** by source alone. Record dated Render dashboard and applicable provider documentation before submission; never treat unknown as unlimited. The following is an explicit configuration/analysis inventory, not live boundary evidence.

| Limit / scope | Value, enforcement and reset | Boundary behavior and evidence |
| --- | --- | --- |
| L-01 memory (web and DB) | Active plan limit unknown; provider hard/soft behavior unknown | Allocation pressure may degrade or terminate service; requests may fail, in-flight work may roll back; database durability depends on provider. Not exercised; confirm plan and metrics. |
| L-02 persistent storage (DB) | Active capacity, retention and expiry unknown; provider enforced | Space exhaustion may reject inserts, while health may still pass; expiration may remove service/data; no continuation/billing claim. Not exercised; confirm dashboard and export strategy. |
| L-03 runtime per request | Provider maximum unknown; internal DB statement timeout default 5,000 ms (100–60,000 configurable, per statement) and connect timeout 3 s | Query timeout can cause safe 503 without receipt; reconnect/transaction failure evidence in phase-4-reliability.md. Not an end-to-end timeout. |
| L-04 monthly cloud hours | Actual quota/reset period/overage unknown; free plan requested | Quota exhaustion may suspend service or require plan changes; charges and reset unknown. Not exercised; owner verifies current provider policy. |
| L-05 CPU and process concurrency | One web instance in blueprint; CPU allocation, effective thread/pool and provider concurrency ceilings unknown | Contention can increase latency or failure rates; local Phase 5 timing supports only measured local workload. Hosted ceiling not exercised. |
| L-06 database connections | Actual provider limit unknown; SQLAlchemy pooled connections with pre-ping | Exhaustion can cause queueing or failure; inspect dashboard. No production limit experiment. |
| L-07 application request size | 65,536 wire bytes per protected JSON request, application hard limit, per request | 65,537 bytes rejected with 413; no partial write; subsequent valid request possible. Exact boundaries covered by independent runner and integration tests (AC-01); no paid overage claim. |
| L-08 bandwidth/API quotas | Provider outbound/inbound limits/reset and overage unknown; no external AI API quota because no external AI invocation | Provider throttling or suspension could impair communication; dashboard and plan needed; not exercised. |
| L-09 retained workload target | 10,000 events / 100 per interaction and 1,000 ordinary requests, up to ten clients, 95% within one second; requirement target, not configured hard cap | Local Phase 5 run passed, not evidence of behavior beyond target or on hosted service. No deliberate cloud saturation. |

For each unknown, add the actual value/unit, source, reset/enforcement, hard-versus-soft classification, continuation/charges, response/in-flight/data/recovery effects and evidence or explicit reason untested. Never deliberately exhaust paid or shared cloud resources without approval. A reduced-limit isolated experiment is preferable when representative; state how it differs from production.

## Release checklist

- [ ] Team agrees final specification, release commit and scope changes; report unresolved gaps.
- [ ] Run static, functional, regression and browser checks at the exact candidate release.
- [ ] Record CI evidence, failing/skipped cases and coverage gaps.
- [ ] Owner confirms hosting plan/resource limits and actual deployment revision; capture health JSON.
- [ ] Coordinate reciprocal pod tests (all suite/service pairs); archive reports with provenance.
- [ ] Reconcile Phase 1 regulatory obligations, provide readable model exports where requested, complete Phase 6 report with honest GenAI disclosure.
- [ ] Review the candidate branch, merge/deploy only with team approval, submit the required artifacts in Gradescope.
