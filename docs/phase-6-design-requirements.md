# Phase 6 design requirements — phase6-design-v1

This milestone inventory maps design requirements from all five engineering models to tester checks. It does not add project API requirements. The machine-readable inventory is [design-requirements.json](../src/traceai/design-requirements.json).

Model coverage is reported only for this team testing its own configured system. A requirement is covered when **all** its listed checks produce evaluated pass/fail responses. Errors and skips do not count; a failed assertion still evaluates the requirement. A partial subset is not counted. Counts describe evaluated design scope, not correctness or completion.

| ID | Design model | Requirement | HTTP check mapping |
| --- | --- | --- | --- |
| DR-01 | Model 1 | Protected submissions reject missing and invalid credentials. | authentication-events-none, authentication-events-invalid |
| DR-02 | Models 1 and 3 | Malformed JSON and invalid event fields are rejected. | scenario-11, scenario-12, scenario-13, scenario-14, scenario-15, scenario-16, scenario-17, scenario-18, scenario-19, scenario-20, scenario-21, scenario-22 |
| DR-03 | Models 1 and 3 | The raw 65536-byte boundary is accepted and 65537 bytes leave no record. | boundary-65536-submit, boundary-65536-storage, boundary-65537-submit, boundary-65537-storage |
| DR-04 | Models 1 and 3 | New valid records return stored receipts. | scenario-03, scenario-04, scenario-05, scenario-06 |
| DR-05 | Model 1 | Identical duplicates do not add a record. | scenario-09, scenario-28 |
| DR-06 | Model 1 | Conflicting reuse of an ID preserves the original. | scenario-10, scenario-28 |
| DR-07 | Models 1 and 4 | Invalid correction links are rejected without partial insertion. | phase4-records-16, phase4-records-17, phase4-records-18, phase4-records-19 |
| DR-08 | Model 1 | Statement and commit failures never acknowledge an unstored event. | Local integration evidence only; uncovered by the HTTP suite |
| DR-09 | Model 2 | Interaction state is derived as in_progress or completed from history. | phase4-timeline-03, phase4-timeline-08 |
| DR-10 | Model 2 | A stopping terminal event derives stopped status. | phase4-timeline-20 |
| DR-11 | Model 3 | Records from different interactions remain separate. | scenario-07, scenario-08 |
| DR-12 | Model 3 | Storage retains exact JSON numeric and timestamp representations. | Local integration evidence only; uncovered by the HTTP suite |
| DR-13 | Model 4 | History is ordered by exact timestamp and deterministic ID ties. | phase4-timeline-17, phase4-timeline-24 |
| DR-14 | Model 4 | Missing/order warnings are recomputed when late records arrive. | phase4-timeline-06, phase4-timeline-08, phase4-timeline-10 |
| DR-15 | Model 4 | Corrections remain separate and leave original records unchanged. | phase4-records-10, phase4-records-11, phase4-records-12, phase4-records-13, phase4-records-14, phase4-records-21 |
| DR-16 | Model 5 | Reports project one deterministic snapshot with records, versions, metadata and warnings. | phase4-reports-10, phase4-reports-11, phase4-reports-13, phase4-reports-15, phase4-reports-23, phase4-reports-25 |
| DR-17 | Model 5 | Reports retain review actions and structural correction annotations. | phase4-reports-10, phase4-reports-15 |
| DR-18 | Models 3 and 4 | Accepted records survive an ordinary application restart. | Local integration evidence only; uncovered by the HTTP suite |
| DR-19 | Model 5 | Unauthenticated histories and reports reveal no interaction records. | scenario-23, scenario-24, phase4-reports-03, phase4-reports-04 |
| DR-20 | Models 1 and 3 | Authorized reset returns the synthetic dataset to empty state. | scenario-29, scenario-30, scenario-31, phase4-reports-26, phase4-reports-27 |

DR-08 is supported by storage/commit failure tests in `tests/integration/test_api.py` and process reliability checks. DR-12 is supported by precision/round-trip integration tests. DR-18 is supported by `tools/check_local_reliability.py`. These do not contribute coverage to the hosted HTTP suite.

The full HTTP profile evaluates 17/20 requirements; three require separate local evidence. Changing this inventory requires a new design version and corresponding tests. This is distinct from the 11 acceptance criteria used for system coverage.
