# Course testing interface

TraceAI exposes the course's cross-team testing interface from the same Render
service as the project API:

| Service | Base URL | Endpoints |
| --- | --- | --- |
| System | `https://traceai-zm1t.onrender.com` | `POST /test/setup`, `GET /test/report`, plus the pod project API (`/api/v1/...`, `/health`) |
| Tester | `https://traceai-zm1t.onrender.com/tester` | `POST /test/setup`, `POST /test/run`, `GET /test/report` |

Both are implemented in `src/traceai/testing_interface.py` and described in
[testing-interface.openapi.yaml](testing-interface.openapi.yaml). Tester and
system test endpoints return errors as `{"message": ..., "source": ...}`; the
project API keeps the pod's `ErrorResponse` format.

## System

- `POST /test/setup` with `{"session_id": "...", "setup": {}}` requires the
  **reset bearer token**, resets the isolated test dataset (the pod's reset
  operation) and returns `201 {"session_id": ...}`. A reused ID returns 409; an
  unavailable database returns `500 {"source": "system"}`; reset disabled by
  configuration returns 403.
- `GET /test/report?session_id=...` needs no token and returns code coverage:
  executable source lines of the `traceai` package observed after that session's
  setup, measured process-wide with Python 3.12's `sys.monitoring`
  (`src/traceai/line_coverage.py`). Each line reports once and is then disabled,
  avoiding repeated callbacks for that code location. No execution credit is
  inferred for imports before setup. The test harness and counter are excluded.
  Report reads do not stop or reset measurement; later project requests may
  increase the active session counts. An admitted new setup seals the previous
  snapshot before resetting data, so old IDs never read a newer session counter. Project traffic carries no session ID, so coordinated serial traffic
  is still required. If monitoring tool IDs are unavailable, counts are `null`
  with an explanatory `basis`.
- Project requests do not carry a session ID. Every session starts from the empty
  dataset, so run one session at a time: a new setup clears the previous session's
  data. Session IDs are held in memory and are lost when the free-tier service restarts.

## Tester

- `POST /test/setup` with `{"target_url": "<system base URL>"}` creates a UUID
  session, calls the target's `/test/setup`, and returns `201` only after the
  target confirms the same ID. Target errors are returned with the target's
  status, message and source unchanged when the target supplies a conforming
  problem body. Malformed bodies/redirects produce a safe 500 system problem.
- `POST /test/run` with `{"session_id": ...}` runs the selected evaluator profile
  in order, reads the target's `/test/report`, and returns a suite report. The
  code default is 42 checks; the Render blueprint selects the 126-check Phase 4
  profile. Each session runs once; later runs return 409. Every planned check is
  accounted for: `fail` for contract differences, `error` with `source: system`
  for unexpected 5xx, and `error` with `source: communication` for timeouts.
  An overall-budget abort preserves partial results and accounts for remaining
  checks without marking them passed.
- `GET /test/report?session_id=...` returns the stored report, or 409 before the
  suite ends. Reports are kept in memory until the service restarts.
- Coverage: `component` counts the five operations of the pod interface (Phase 2
  Section 5.1) exercised by an executed test; `system` counts acceptance criteria
  AC-01 to AC-11 (from `docs/requirements.json`) exercised by an executed test;
  `code` is copied from the target's system report. Own-team runs additionally
  include `model`, using the versioned [20-requirement design mapping](phase-6-design-requirements.md).
  Cross-team reports omit `model`. All mapped checks must execute for a design
  requirement to count; duplicate tests never inflate the count.

## Credentials

The tester sends bearer tokens only to origins it holds tokens for. For this
deployment it uses its own tokens when the target origin matches
`TRACEAI_PUBLIC_URL` (or Render's `RENDER_EXTERNAL_URL`). To test another team's
protected system, set `TRACEAI_TESTER_TARGET_TOKENS` in Render to
`{"https://their-host": {"api": "...", "reset": "..."}}`. Never put tokens in URLs,
the registry, or the repository.

## Check it like the graders do

```sh
python tools/check_testing_interface.py --tester https://traceai-zm1t.onrender.com/tester --target https://traceai-zm1t.onrender.com --allow-test-reset --same-team
```

This needs no credentials. It prints the outcome counts, coverage and any
non-passing tests, and exits 1 if a response is not in the required format.
This suite resets synthetic target data. Use `--preflight` instead of
`--allow-test-reset` for read-only readiness. CI runs the suite against a local
server with `--require-pass`. See [delivery instructions](phase-4-delivery.md)
for private JSON artifacts, blocked/partial-run handling and both cross-team directions.

## Registry entry

- System base URL: `https://traceai-zm1t.onrender.com`
- Tester base URL: `https://traceai-zm1t.onrender.com/tester`
- Access / run notes: Tester needs no credentials and holds its own access to our
  system. System `/test/setup` and the project API need bearer tokens (reset token
  for setup); request them privately from Team 106. Run one session at a time;
  setup resets the test dataset. Max times: tester setup 120 s (includes a
  free-tier cold start), tester run 300 s, system setup 90 s.


## Optional Phase 4 timeline profile

The HTTP setup/run/report formats above are unchanged. The code default remains
42 checks; the Phase 4 Render blueprint selects 126. `TRACEAI_TEST_TIMELINE_ENABLED=true` selects 68 checks, adding the
warning and late-arrival scenario; the CLI selects it with `--phase4-timeline`.
AC-03 is then counted as exercised, with rule-alignment limitations documented in
[phase-4-timeline.md](phase-4-timeline.md). Reports still distinguish pass/fail/error/skip.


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
tester runs. The code default remains 42 checks; the Phase 4 Render blueprint enables this profile; registry base URLs and HTTP request
fields stay unchanged. Test runs reset the authorized synthetic target data.

## Active tester and release metadata

`GET /tester` (also `/tester/`) describes the active profile and planned check
count without creating a session or resetting records. It now provides a useful
response when a person opens the registered tester base URL. The Render blueprint
sets `TRACEAI_TEST_REPORTS_ENABLED=true` for the 126-check Phase 4 suite; `/tester`
confirms whether that environment setting is actually active after Blueprint sync.

Hosted checks have a 240-second overall budget, with individual requests bounded
by the remaining budget (at most 30 seconds). The final code-coverage lookup can
add at most 30 seconds. A budget abort returns 500 with a stored partial report;
remaining checks are accounted for as errors/skips, not successes. Cleanup may be
unrun after an abort; a subsequent authorized setup resets the target dataset.

`GET /health` identifies the project contract in `X-TraceAI-Contract`; Render's
Git SHA is included in `X-TraceAI-Revision` when available and valid. No secret
configuration values are exposed.


## Phase 5 target restrictions

Tester setup rejects an unapproved origin with HTTP 403 before making any outbound
request. Approved origins come from `TRACEAI_PUBLIC_URL` (falling back to
`RENDER_EXTERNAL_URL`), dictionary entries in `TRACEAI_TESTER_TARGET_TOKENS`, or
`TRACEAI_TESTER_ALLOWED_TARGETS`, a JSON array such as `["https://peer.example"]`
for a peer that needs no credentials. Empty/malformed configuration grants no
extra access. Approval is origin-wide (scheme, host and explicit port), including
all paths and the operator's trusted DNS resolution. Redirects are not followed.

Only approve services you operate or have permission to test: setup and runs
reset synthetic data. Configured peers continue to work without a new setting.
The tester endpoints remain public for the course interface, so an approved
origin is not caller authentication or permission to run concurrent sessions.
Coordinate access and restrict external ingress outside scheduled demonstrations
when necessary; do not use this deployment for sensitive or production records.


## Course specification conformance (interface 1.4.0)

The supplied course interface requires model coverage only for same-team runs.
The tester identifies its own system from the exact configured `TRACEAI_PUBLIC_URL`
(or `RENDER_EXTERNAL_URL`) base URL, including its path. An approved peer is not
therefore an own-team target. Own-team reports include `coverage.model`; cross-team
reports omit it, including aborted reports. The checker uses `--same-team` for
own-team evaluation and defaults to cross-team otherwise. The registry identifies
team ownership; a common hostname alone does not prove it.

Model coverage uses **phase6-design-v1**, the 20 existing design requirements in
[the versioned mapping](phase-6-design-requirements.md). All checks listed for a
requirement must produce evaluated pass/fail responses before it is counted; errors/skips do not count. The full
HTTP suite covers 17/20; three requirements need local integration evidence.

### Serial session admission and handoff

A system setup is rejected with 409, without resetting data, while project calls
are in flight or the active session has not retrieved coverage since its last
project call. During accepted preparation, project requests receive a safe 503.
Coverage lookup does not end measurement: later project calls mark the session
active again and can increase counts. Once project calls finish and coverage has
been read, a new setup may take over; it seals the prior session's counts before
resetting. Old reports remain attributable to their original IDs.

The tester reserves each target origin from successful setup through suite
completion/abort. A conflicting setup returns 409 without calling the target.
Invalid requests do not consume or release a session. After abort, retrieve the
partial report; create a new session to retry, never rerun the old session.

Project requests carry no session ID, so the pod's permitted operating mode is
serial: finish the old suite before handing off. A setup after its coverage has
been read is an explicit handoff; the old caller must not resume project calls
after that handoff. Unlabelled late traffic cannot be identified as belonging to
an old session. External monitoring also counts as traffic and may require a new
coverage read before handoff. These limits are not concurrent session isolation.


### Bounded tester sessions (Phase 6 hardening)

The project API and course report format remain unchanged. Limits are process-local,
configurable with optional environment variables; no new credentials are required.

| Environment variable | Default | Meaning |
|---|---:|---|
| `TRACEAI_TEST_SESSION_TTL_SECONDS` | 900 | Maximum time a ready tester session can wait to start; system lease also includes the setup/run/report time budgets |
| `TRACEAI_TEST_REPORT_TTL_SECONDS` | 3600 | Retention of completed/aborted tester reports and retired system coverage snapshots |
| `TRACEAI_TEST_SESSION_LIMIT` | 128 | Maximum stored sessions per registry; oldest retired reports can be evicted earlier when full |
| `TRACEAI_TESTER_CONCURRENT_LIMIT` | 2 | Maximum preparing, ready or running tester suites across approved origins |
| `TRACEAI_TESTER_SETUP_LIMIT_PER_MINUTE` | 12 | Sliding-window limit on admitted tester setup attempts, including failed outbound setup |

Expired or evicted IDs return the existing 404 problem format. Setup admission
or rate conflicts use the existing 409 problem format and make no outbound
setup/reset request. Cleanup is lazy on subsequent testing-interface requests.
Running tester suites and in-flight project requests are never evicted. A system
lease can expire after its time budget without a coverage read, permitting
recovery from an abandoned session; its last coverage snapshot remains readable
until expiry/eviction. After this handoff, callers must not resume old project
requests. These bounds do not authenticate callers, isolate projects, or provide
a distributed rate limiter; save evidence promptly and coordinate synthetic runs.

For own-team release verification, add `--strict-coverage` to
`tools/check_testing_interface.py --same-team --allow-test-reset`. It requires
measured code and model counts, compares the tester code measurement with the
independent system snapshot, and recomputes model coverage from the local design
inventory. The system snapshot may contain additional observed lines, but its
denominator must match and counts must not decrease. Cross-team checks still
accept the course's nullable measurements. CI enables strict coverage for the
own-team test.
