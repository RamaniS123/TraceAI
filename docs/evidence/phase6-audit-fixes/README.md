# Audit-fix validation evidence

This is a technical validation record, not a course report or deployment approval.

- Base: `5055d6aa4f0bb6463a5e2fe742af9aeb348975a0` (remote main when work began).
- Tested source: `0bfb7f1a2c01911f5829a8d824fb0837d0c7ca98` on local branch
  `fix/phase6-audit-corrections`. The evidence commit changes no application source.
- Original checkout and historical evidence are unchanged. No push, merge or
  deployment was performed.

## Regression evidence

The original three coverage regressions failed before the fixes: see
`before-fixes.txt` and `before-fixes.xml`. They reproduce inferred credit for an
unexecuted module branch, replacement of an earlier session's report, and acceptance
of another session's coverage. The test file was subsequently extended to cover
observed lines and a session never fetched before the next setup.

`status-before.txt`/XML preserve the two status-reporting failures before that fix.
`focused-after.txt`/XML record 51 focused passes. `pytest.xml` and
`regression-3.log` record 281 passes, no skips, with one existing TestClient
deprecation warning. `regression-commands.json` pins revision, commands and exits.

Other results:

- Migrate twice and ORM/schema check passed (`regression-0..2.log`).
- Five reliability groups passed (`reliability.json`).
- Contract, pip compatibility, Ruff, Bandit and pip-audit passed
  (`static-commands.json`, `static-*.log`). Bandit emitted suppression-comment warnings.
- HTTP profiles passed 42/42, 68/68, 99/99 and 126/126 (`http.log` and profile JSON).
- Local tester exchange passed 126 checks with operation 5/5, criterion 9/11 and
  selected model-element 11/12 coverage (`tester-exchange.json`). These are
  exercised scopes, not full requirement certification.
- Earlier session snapshot remained unchanged after a new setup
  (`session-attribution.json`).
- Fixed Docker image built and passed 126 HTTP checks; existing browser scenario
  passed (`docker-build*`, `deployment-browser*`, `container-http.json`, `browser.log`).
  Screenshots and synthetic JSON download are in `reports/browser/`.

## New isolated capacity and performance runs

Regression and benchmark use distinct new PostgreSQL databases and named volumes.
Only regression tests reset their own dataset. The historical retained benchmark
is never configured. Generated credentials are private outside the repository.

`capacity.json`, its manifest, receipts and stage reports record 10,000 accepted
events across 100 interactions of 100 each, exact views before/after an application
restart, and retained inventory. No benchmark reset is performed.

`benchmark.json` is a new monitoring-off run. `benchmark-active-confirmed.json`
is a separate run with monitoring enabled after the application factory. The
startup/shutdown evidence is `benchmark-active-confirmed-counter.json`.

Both runs retain all 1,000 requests (500 histories and 500 audit reports), use ten
clients with ten observed in flight, and verify all 10,000 records before and
after. All responses were correct and all application durations were <=1 second.

| Run | Application p95 | Application maximum | Client elapsed p95 |
| --- | --- | --- | --- |
| Monitoring off | 34.065838 ms | 71.457009 ms | 215.780387 ms |
| Monitoring active, confirmed | 24.205558 ms | 78.472395 ms | 221.081348 ms |

These are single warm local runs on a shared machine, not controlled estimates
of instrumentation overhead, cold starts, or hosted performance. Application
response-ready time excludes external network and body transfer; client elapsed
time is retained separately. `performance-recomputation.json` records independent
row-count, sequence, response-hash and percentile checks.

The earlier `benchmark-active.json` attempt also passed the workload, but its
atexit activation record was not written on Uvicorn signal exit. It is preserved
without claiming confirmed monitoring. The harness was corrected to write on
startup/lifespan shutdown, and the confirmed run used distinct filenames.

## Reproduction

Use Python 3.12+ with `requirements-dev.lock`; static tool versions are in
`.github/workflows/ci.yml`. Private database configuration is a JSON object with
`regression.url` and `benchmark.url`, both explicitly local, migrated `*_test`
databases. Never substitute Render, peer or historical benchmark URLs.

```sh
python docs/evidence/phase6-audit-fixes/run_validation.py --database-config /secure/private/databases.json --phase regression
python docs/evidence/phase6-audit-fixes/run_validation.py --database-config /secure/private/databases.json --phase capacity
python docs/evidence/phase6-audit-fixes/run_validation.py --database-config /secure/private/databases.json --phase benchmark
python docs/evidence/phase6-audit-fixes/run_validation.py --database-config /secure/private/databases.json --phase benchmark-active --run-label benchmark-active-confirmed
```

Use a new empty benchmark database and a new evidence directory for a new seed;
the loader refuses an existing manifest/nonempty database. Do not overwrite these
results. Exact executed argv, times and exits are in each `*-commands.json`.

The `runtime/sitecustomize.py` harness is enabled only through the explicitly
recorded PYTHONPATH for local load/benchmark commands. It supplies an HTTP
transport restricted to owned loopback addresses while preserving inherited proxy
variables. The active mode wraps the local app factory/lifespan to observe
instrumentation without enabling reset or adding a deployed configuration flag.
It is not copied into the deployment image.

`run_http.py` and `run_deployment_browser.py` use the private config selected by
`TRACEAI_AUDIT_DATABASE_CONFIG`; source and command records document their exact
local overrides. Database URLs and generated tokens are not retained in evidence.

## Remaining limits

`hosted-readonly.json` records proxy denials, not application failures. No Render
or Team 103 setup, reset or load request was made. Actual deployment revision,
final reciprocal testing, hosted performance and provider resource/retention
facts remain unverified. No hosting settings were changed.

`manifest.json` provides hashes for this evidence package. New database inventory
is recorded in `retained-databases.json`; containers are stopped with their named
volumes retained, rather than deleting the new 10,000-event dataset.
