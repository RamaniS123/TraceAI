# Regulatory compliance case

TraceAI is a record-keeping service for AI interactions. It **supports** a provider
or deployer in meeting record-keeping and oversight obligations under the EU AI Act
(Regulation (EU) 2024/1689). It does not certify compliance, assess AI outputs or
replace a legal or conformity assessment. All data in the deployed service is
synthetic.

This case is structured as claim → argument → evidence → residual gap. The
[known limitations](known-limitations.md) list the gaps in full.

## Top-level claim

> When an AI system sends its interaction events to TraceAI, TraceAI keeps an
> ordered history of the submitted events, retaining originals alongside human
> review and linked corrections, and can present it for audit, so that the operator can
> use it as part of its evidence for Art. 12, 14 and 26 obligations.

Scope assumptions:
- The AI system (not TraceAI) decides which events to send and sends them.
- Legal applicability of the Act to a given AI system is decided by its operator.
- TraceAI's own conformance is shown against its specification
  ([pod specification](pod-specification.md), OpenAPI 0.4.2).

## Obligation mapping

| Obligation (Reg. 2024/1689) | What TraceAI does | Requirements | Evidence |
|---|---|---|---|
| **Art. 12(1)** High-risk systems must technically allow automatic recording of events (logs) over their lifetime | Accepts structured events through an authenticated API, validates them strictly and stores them transactionally. It never confirms an event that was not stored. | REQ-01, 07, 08 | AC-01 and AC-06 checks in [requirements.json](requirements.json); 126/126 cross-team runs ([evidence](evidence/)); storage-failure integration tests |
| **Art. 12(2)** Logs must enable identifying risk situations, post-market monitoring and operational monitoring | Groups events by interaction and orders them by exact timestamp. Flags missing or out-of-order stages, records model and application versions, and recomputes the history on every read so late events are included. | REQ-02, 03 | [Models 1, 2 and 4](phase-5-models.md); AC-02 and AC-03 checks |
| **Art. 12 (integrity of logs)** Records must be reliable over time | Accepted events are never updated through the API. Duplicates are stored once; conflicting reuse of an event ID returns 409. Corrections are new linked events, and the original is kept. | REQ-04, 09 | AC-04 and AC-07 checks; correction-link tests; restart and persistence tests ([Phase 4 reliability](phase-4-reliability.md)) |
| **Art. 14** Human oversight | Records human-review events (`reviewerId`, action, reason) and shows them in the audit report. TraceAI records oversight; it provides no override or stop control. | REQ-05, 06 | AC-05 checks; [Model 5](phase-5-models.md); audit report tests |
| **Art. 26(5)–(6)** Deployers monitor operation and keep logs under their control | Read-only history and audit-report endpoints, plus a browser view, let a deployer monitor operation. The report is deterministic and carries a disclaimer that it is not a compliance verdict. | REQ-06, 14 | Browser tests in CI; audit-report profile (`phase4-reports`) |
| **Art. 19 / 26(6)** Keep logs for at least six months | **Not met.** The free-tier database has an unconfirmed expiry, and TraceAI has no retention policy, backup or export schedule. | REQ-09 (partial) | LIM-07 in [known limitations](known-limitations.md) |
| **Art. 16(a)** Providers ensure Section 2 requirements are met | TraceAI supplies evidence for the record-keeping part, not the AI system's own conformity. TraceAI's own conformance evidence is CI (static analysis, unit and integration tests, live-server API tests, browser tests, a Docker build) plus the cross-team runs. | All | [CI workflow](../.github/workflows/ci.yml); [testing](testing.md) |
| **Art. 15** Accuracy, robustness | Out of scope: TraceAI does not evaluate AI outputs. | — | — |

## Supporting controls (cross-reference)

Record integrity also depends on access control and safe failure. Those controls
are argued in the [cybersecurity case](cybersecurity-case.md):
- bearer authentication with constant-time comparison;
- a separate reset token, with reset disabled by default;
- a 65,536-byte input cap;
- no partial writes, and a safe 503 when storage fails;
- no secrets in errors or logs.

## Residual gaps (summary)

1. No six-month retention guarantee (Art. 19 / 26(6)). **High.**
2. No per-user or tenant authorization: any API-token holder can read every
   interaction. Not suitable for multi-party production data.
3. No cryptographic tamper evidence such as hash chaining or signatures. Integrity
   relies on the API never updating stored records and on trusting the database
   operator.
4. Oversight is recorded, not enforced (Art. 14).
5. No independent legal review or external audit has been performed.

**Conclusion:** within its stated scope and with synthetic data, TraceAI provides
traceable evidence that supports Art. 12 record keeping and Art. 14 and 26
oversight documentation. Gaps 1–3 must be closed before the logs could serve as
the system of record for a real high-risk AI system.
