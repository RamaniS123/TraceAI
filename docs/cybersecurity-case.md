# Cybersecurity case

This case builds on the [Phase 5 threat model and security review](phase-5-security-review.md)
(assets, trust boundaries, data-flow diagram, findings SEC-01 to SEC-08). Its
structure is threat → control → evidence → residual risk. It is a source review
with automated checks, not an independent penetration test.

## Top-level claim

> For its intended use (synthetic data in a coordinated classroom deployment),
> TraceAI applies bearer authorization to project API reads and writes and a
> separate reset permission to the project reset route. Input validation,
> transactions and safe errors limit malformed writes and information exposure
> in the tested cases. The public tester can reset approved synthetic targets
> without caller authentication; target approval limits destinations, not callers.
> These controls support classroom use within the residual risks below; they do
> not establish production security or independent acceptance of those risks.

**Assets:**
- event records, review and correction links, and audit reports;
- API, reset, database and peer credentials;
- service availability.

**Adversaries:**
- an unauthenticated Internet caller;
- a holder of the ordinary API token;
- a caller of the public tester;
- a malicious or compromised peer response.

**Trusted:** Render ingress and TLS, the hosting operator, and the database
administrator.

## Threats, controls and evidence

| ID | Threat | Control | Evidence | Residual |
|---|---|---|---|---|
| C-01 (SEC-03) | Unauthenticated read, write or reset | Bearer tokens on every project route, compared in constant time (`auth.py`). The ordinary token cannot reset. Reset needs a separate reset token, `TRACEAI_TEST_RESET_ENABLED`, and `{"confirm": true}`. | `authentication-*` and scenario-23–26 checks; `phase4-reports-03/04`; AC-09 | Tokens are shared, long-lived and never expire (C-R2) |
| C-02 (SEC-04) | Malformed or oversized input, injection, partial writes | Request body read with a hard 65,536-byte limit (413 above it). Duplicate JSON keys and non-finite numbers rejected. Strict schemas (422). ORM bound parameters. One transaction per event, with the correction link checked before commit. | `boundary-65536/65537` checks; scenario-11–22; correction-link tests; [Model 1](phase-5-models.md) | Within tested cases |
| C-03 (SEC-05) | Secrets, SQL, paths or stack traces disclosed in errors or logs | Fixed error bodies; hidden SQL parameters; a safe startup failure message; redacted access logs. | Canary tests in `tests/test_safety.py` (unexpected, storage, parser and malformed peer failures); REQ-12 | Hosting-provider logs are outside app control |
| C-04 (SEC-06) | Stored text runs as script in the browser (XSS) | Page rendering uses `textContent` only. CSP is `default-src 'self'; object-src 'none'; frame-ancestors 'none'`. The token is kept in JavaScript memory, not browser storage. | Playwright browser tests in CI; `main.py` security headers | — |
| C-05 (SEC-01) | Tester used for server-side request forgery against internal or metadata hosts | An origin allowlist is checked before any network activity: own origin, configured peers, and an explicit JSON list. Anything else gets 403. | Target-policy tests; denied metadata-origin request recorded at 403 in [security results](phase-5-security-results.json) | Trusts DNS for approved names; no DNS-rebinding defense |
| C-06 (SEC-02) | Peer credentials sent to the wrong host | Tokens are chosen by exact target origin and never come from the caller. Redirects are not followed. | Redirect regression and token-scoping tests (`tests/test_testing_interface.py`) | — |
| C-07 | Vulnerable third-party dependencies | Pinned lock files. CI runs `pip-audit` on both locks and fails if any known vulnerability is found. Phase 6 bumped `certifi` and `opentelemetry-api` for published advisories. | CI "Static analysis" step | New advisories appear over time; CI must keep running |
| C-08 | Insecure code patterns | CI runs `bandit` over `src`. Two documented suppressions in `startup.py`: binding to all interfaces is required by the container, and `execv` takes a fixed argument list with no shell. `ruff` runs the pyflakes and syntax-error rules. | CI "Static analysis" step | Static tools give limited coverage |
| C-09 (SEC-07) | Public tester triggers resets or exhausts CPU and memory | A per-run deadline of 240 s (30 s per check), body-size bounds, bounded session retention, and process-local setup-rate/admission limits. Only approved targets can be reset. | Run-budget abort test | **Open:** callers are not authenticated; process-local limits are not a complete DoS defense (C-R1) |
| C-10 (SEC-08) | Plaintext transport to a peer | HTTPS on Render. An HTTP peer works only if the operator explicitly approves it. | Configuration review | **Open:** an approved HTTP peer exposes tokens on the network path (C-R3) |
| C-11 | Loss of records (availability, integrity) | Startup migrations; a health check that returns 503; storage failures return a safe 503 and never a false success. | AC-06 and AC-07 tests; [Phase 6 runbook](phase-6-runbook.md) FM-01 | **Open:** database expiry and backups unconfirmed (LIM-07) |

## Residual risks for synthetic classroom use

| ID | Risk | Severity | Required before real data |
|---|---|---|---|
| C-R1 | Anyone can call the public tester and reset approved synthetic data despite bounded session retention and admission/setup-rate limits. | High | Restrict `/tester` and `/test/*` at ingress or add caller authentication; consider distributed rate limits |
| C-R2 | Shared bearer tokens that never expire and can't be revoked; no per-user or tenant authorization | Medium | Per-user credentials, rotation and revocation, tenant-scoped access |
| C-R3 | An approved HTTP peer exposes credentials | High | Require HTTPS for all peers |
| C-R4 | Hosting or database operator compromise; no tamper-evident log | Medium | Hash-chained or signed records, least-privilege database roles |
| C-R5 | No independent penetration test | Medium | External assessment |

**Conclusion:** the controls above, verified by the CI test and static-analysis
steps and by the cross-team runs, support the claim for synthetic classroom use.
C-R1 to C-R5 rule out production use with real records until they are addressed.

Conforming system setup problem messages are forwarded unchanged as required by the course interface. Approved peer operators must keep those messages free of credentials/internal details. Malformed problem bodies are replaced by a safe 500; peer text must be displayed as text, not executable markup.
