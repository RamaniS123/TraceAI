# Automated testing — Phase 5

## CI on GitHub

`.github/workflows/ci.yml` runs on pushes to main, pull requests, and manual
workflow dispatch. It uses Python 3.12 and a new PostgreSQL 16 service for each
job. No hosting account or repository secrets are required for these local CI
checks. The database password in the workflow is a disposable CI-only value;
API and reset tokens are generated for that job and masked in its logs.

The job installs the pinned dependencies, checks package compatibility, validates
the contract/fixtures, applies migrations twice, checks ORM/schema agreement,
runs pytest, starts Uvicorn, and runs the independent HTTP evaluator. It also builds and
evaluates the Docker deployment image. It preserves
the evaluator's exit status and stops the server on completion. JUnit and JSON
results are uploaded as the `phase-3-test-results` artifact even on test failure.
Reports exclude raw response bodies, request authorization headers, and tokens.

The November 21 Phase 5 regression has 262 passing pytest cases, plus a separate
Playwright browser scenario, five process/reliability groups and deployment-image
validation. Exact current results/gaps are in [phase-5-regression.md](phase-5-regression.md).
The November 18 [capacity/performance results](phase-5-performance.md) remain
separate local workload evidence. The independent
evaluator retains 42 baseline checks and offers 68/99/126-check Phase 4 profiles.
The Render blueprint selects the 126-check profile for the hosted tester.
A passing pytest count is distinct from a passing deployed-service evaluation.

## Run the independent evaluator against either team

Use a checkout of this repository for its shared contract and fixtures. The
runner imports no application or database code and does not need PostgreSQL,
Docker, FastAPI, or access to a team's internals. Install only its dependencies:

```sh
python -m venv /tmp/traceai-api-tests
/tmp/traceai-api-tests/bin/python -m pip install -r requirements-api-tests.txt
```

Supply the selected team's credentials securely through process environment
variables `TRACEAI_API_TOKEN` and `TRACEAI_RESET_TOKEN`. Alternatively create a
private local file containing those two names and use `--env-file`; process
environment takes precedence. Keep credential files ignored by Git, for example
`.env.team103` and `.env.team106`. Do not put tokens in command-line arguments.

**This suite deletes the selected service's test dataset.** Use only an isolated
classroom/test deployment whose owner has authorized reset, with reset enabled.
It refuses to send requests until `--allow-test-reset` is provided. The URL must
be the service origin, without `/api/v1`; remote requests require HTTPS. HTTP is
supported only for loopback development. TLS verification remains enabled, and
redirects are not followed, so credentials stay on the selected origin.

Example (replace the illustrative URL and use that team's credential file):

```sh
/tmp/traceai-api-tests/bin/python tools/run_phase3_api_tests.py \
  --base-url https://team103.example.com \
  --env-file .env.team103 \
  --allow-test-reset \
  --report reports/team103.json
```

Repeat with the other team's base URL and credentials. The evaluator uses the
same fixed inputs and expected outputs for both teams. These results validate
the selected functional profile. Both directions passed the adopted 0.4.2 baseline
on November 1. The fresh November 21 forward suite passed; the independent peer
system report remained network-blocked; the November 22 peer-supplied reverse report later recorded 130/130. Final-release reciprocal verification remains pending.

For a local running service, using its isolated test dataset:

```sh
.venv/bin/python tools/run_phase3_api_tests.py \
  --base-url http://127.0.0.1:8000 \
  --env-file .env \
  --allow-test-reset \
  --report reports/local-api.json
```

`--wait-seconds 20` optionally polls health before testing a newly started
service. `--timeout 5` controls each HTTP request. Missing credentials, an invalid
URL, or missing reset consent yields exit 2 without making network requests.
Do not use the local example against a database whose contents you need to keep.

## Coverage and results

The 42 checks consist of:

- The 31-step shared scenario: health, reset, valid and invalid submissions,
  interaction separation, deterministic ordering/status, duplicate/conflict
  handling, authentication, reset permissions/confirmation, and reset repeatability.
- Four additional missing/invalid-authentication checks for write/reset operations.
- Six size-boundary checks: reset, submit, and verify storage for both the exact
  65,536-byte body and the rejected 65,537-byte body.
- One final cleanup reset, attempted after the first write even if a check fails.

Every response must have the documented status, JSON content type, and schema.
Where a shared expected body exists, contents must also match. Later checks in
the dependent scenario are marked unrun after a failure; they are never counted
as passes. An unhealthy service is not reset. Cleanup failures make the run fail
and may require authorized manual cleanup before another run.

Exit codes: 0 = all checks passed, 1 = service/test failure, 2 = runner
configuration or report-writing error. Reports contain a fresh run ID and UTC
start/finish timestamps, separate passed/failed/unrun counts, and sanitized check
messages. A configuration failure replaces an old report with a failed result
when the report path is writable. Unwritable reports cause exit 2; always inspect
the exit code and run ID rather than trusting an old result file.

## Requirement and operation status from a report

`tools/phase_status.py` turns an evaluator report into the phase report's
requirement entries (Q1.1) and operation table (Q3.1). Requirement names,
acceptance-criterion mappings and known gaps live in `docs/requirements.json`;
pass/fail evidence comes only from the report. It needs no extra dependencies:

```sh
python tools/phase_status.py reports/render-api.json --label "Team 106 on Render" --output reports/render-status.txt
```

A requirement is complete only when every mapped check passed and no gap is
recorded; failed or unrun checks make it partial and are named. Operations not
in the Phase 3 contract are listed as not implemented. Update `docs/requirements.json`
when scope changes; `tests/test_phase_status.py` fails if it names a check the
evaluator no longer has.

## Historical Phase 3 chunk 4 validation

The workflow passed actionlint 1.7.7. Its commands were exercised locally from a
fresh Python environment and a newly created disposable PostgreSQL database.
All pytest and contract checks passed; all 42 external checks passed twice on a
running Uvicorn server. The evaluator was also exercised from an environment
containing only `requirements-api-tests.txt`.

This is local evidence. The GitHub API denied workflow-status access from the
cloud workspace; a hosted Actions result must be checked separately in GitHub.
At that historical checkpoint no public deployment or peer evaluation had yet
occurred; the current Phase 5 results above supersede that status.
The Render launch is described in [deployment instructions](deployment.md).
The existing HTTPX/Starlette TestClient deprecation warning remains non-failing.


## Phase 4 timeline increment

The opt-in `--phase4-timeline` evaluator profile runs 68 checks, including the
26-step warning/late-event fixture. The default profile remains 42 checks.
Use `TRACEAI_TEST_TIMELINE_ENABLED=true` to select the same profile on the hosted
tester. See [timeline rules and verification](phase-4-timeline.md). New schema
warnings are machine-readable; displaying them in the frontend is a later chunk.


## Phase 4 review and correction profile

`--phase4-records` runs the 99-check profile (42 baseline + 26 timeline + 31
review/correction checks). The hosted tester selects it with
`TRACEAI_TEST_RECORDS_ENABLED=true`. Default 42-check behavior and HTTP control
formats are unchanged. See [record-link rules and evidence](phase-4-records.md).
Review/audit and persistence/correction criteria are only partially exercised;
this profile is not a claim that audit reporting or all Phase 4 work is complete.

## Phase 4 audit-report profile

See [phase-4-reports.md](phase-4-reports.md) for the optional 126-check
`--phase4-reports` profile (including earlier timeline/record checks). Set
`TRACEAI_TEST_REPORTS_ENABLED=true` on the web service to select it for hosted
tester runs. The default remains 42 checks; registry base URLs and HTTP request
fields stay unchanged. Test runs reset the authorized synthetic target data.

## Cross-team delivery evidence

See [phase-4-delivery.md](phase-4-delivery.md) for the read-only readiness mode,
explicit destructive-run flag, exact JSON report artifacts, contract comparison,
release-identification headers and current Team 103 blockers. Two local instances
passing tests in both directions is not evidence of a Team 103 run.

## Dataset separation for final delivery

Use `.env.phase5-regression` for resetting regression/recovery/browser/image checks.
Keep `.env.phase5` and its 10,000-event manifest for read-only verification and
benchmarks. Do not run suites against both databases interchangeably. The
[demo helper](phase-5-demo.md) appends unique synthetic records to the regression/
demo service and never resets. Local validation in a proxied workspace may need
an explicit local HTTP transport; external targets retain proxy/policy handling.
