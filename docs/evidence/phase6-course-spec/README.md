# Supplied course-interface conformance validation

Tested application source: `935b1ba6233e1d1b0f7ae32db04825bd66db7a24`.
This evidence supplements, rather than rewrites, the earlier audit-fix evidence.
`supplied-interface-spec.txt` preserves the user-supplied requirements used here.

## Implemented corrections

- Own-team suite reports require model coverage; cross-team reports omit it.
  The checker uses explicit `--same-team` for own-team evaluation. Schema 1.4.0
  includes separate own-team and cross-team definitions.
- `phase6-design-v1` maps 20 existing design requirements across Models 1–5 to
  exact test IDs. All mapped checks must be evaluated (pass/fail); errors/skips
  do not count. Three requirements need local integration evidence and remain
  uncovered in hosted HTTP reports. A passing full HTTP suite evaluates 17/20.
- System coverage report reads do not stop monitoring. Later project requests
  can update counts. An admitted new setup seals the old session snapshot.
- Valid setup errors retain the target's exact status, message and source;
  malformed bodies/redirects produce a safe 500. Approved peer operators remain
  responsible for keeping conforming messages free of sensitive content.
- Setup rejects in-flight or unreported active project traffic. Tester setup
  reserves a target until the suite finishes/aborts. This is a serial handoff
  protocol, not isolation of concurrent unlabelled callers. A caller must not
  resume an old suite after admitting a new setup; see testing-interface.md.

## Final local results

- 290 pytest cases passed, no skips (`pytest.xml`, `regression-confirmed-3.log`).
- 85 focused conformance/security cases passed (`focused-final.log`).
- All four HTTP profiles passed: 42, 68, 99 and 126 checks. The complete local
  own-team tester exchange passed 126 checks with 17/20 model coverage.
- Five process/reliability groups passed (`reliability.json`).
- Contract, pip compatibility, Ruff, Bandit and dependency audit passed
  (`static-commands.json`).
- Deployment image build and its 126-check profile passed; browser scenario
  passed (`deployment-browser*`, `container-http.json`, `reports/browser/`).

The new benchmark database established in the earlier audit-fix run was retained,
not reset or reloaded. Both new benchmark runs fully verify its 10,000 events
before and after 1,000 requests (500 histories/500 reports, ten clients).

| Source 935b1ba run | Correct and <=1 s application time | Application p95 | Application maximum |
| --- | --- | --- | --- |
| Monitoring off | 1,000/1,000 | 27.381829 ms | 91.759030 ms |
| Monitoring active, confirmed | 1,000/1,000 | 28.650117 ms | 80.150115 ms |

`benchmark-active-current-counter.json` confirms monitoring activation. Every raw
request is retained in the benchmark JSON reports. Response hashes and p95 were
recomputed independently. These are warm local samples, not a controlled overhead
estimate, hosted measurement, or cold-start guarantee. Client elapsed timings
remain separate from application response-ready timings.

## Resolved validation-environment failures

An initial database restart reassigned loopback ports; the old private URLs
caused connection failures. The private URLs were refreshed, and validation was
rerun. Those connection-failure tracebacks contained generated local credentials;
repository copies are redacted. Original raw copies are retained privately outside
Git. `redaction-record.json` records their original hashes without secret values.

One later attempt mistakenly overlapped HTTP and regression resets on the same
database. Its failed artifacts are retained in `interference-attempt/`; paths
inside those records refer to their original filenames before relocation. HTTP
validation was then moved to a separate disposable database and both routines
passed. The benchmark database was never part of those reset-based routines.

## Reproduction and provenance

`run_validation.py`, `run_http.py` and `run_deployment_browser.py` record the
reproduction harnesses. Private database URLs are selected via
`/workspace/traceai-fix-validation/private/databases.json`; the separate HTTP
database uses `http-database.json`. Credentials are not committed. Source
revision, exact argv, timestamps and exits are in the command JSON records.

The local-only runtime hook restricts transport to owned loopback addresses and
optionally enables monitoring after app creation. It changes no deployed flag or
route. Its startup/shutdown activation record is separate from the workload.

The copied capacity manifest identifies the retained new benchmark dataset; its
original seed/restart evidence remains in `../phase6-audit-fixes/`. No historical
benchmark dataset was configured. November cross-team reports remain historical;
`historical-format-check.json` only verifies their permitted cross-team shape.

`manifest.json` hashes the public evidence files. Generated credentials are scanned
before committing/pushing. GitHub CI for the new PR head is assessed separately;
older successful workflow runs do not validate this revision. No merge, deployment,
hosted setup, reset or load test was performed.
