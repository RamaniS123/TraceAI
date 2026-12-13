"""Status tables printed from evaluator reports stay accurate and in sync with the evaluator."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location('phase_status', ROOT / 'tools/phase_status.py')
status = importlib.util.module_from_spec(spec)
spec.loader.exec_module(status)

CHECKS = status.evaluator_checks()
DATA = json.loads((ROOT / 'docs/requirements.json').read_text(encoding='utf-8'))


def report(tmp_path, **overrides):
    rows = [{'name': check['name'], 'status': overrides.get(check['name'], 'passed')} for check in CHECKS]
    counts = {s: sum(row['status'] == s for row in rows) for s in ('passed', 'failed', 'unrun')}
    path = tmp_path / 'report.json'
    path.write_text(json.dumps({'runId': 'synthetic-run', 'startedAt': '2026-10-17T00:00:00+00:00',
                                'status': 'failed' if counts['failed'] or counts['unrun'] else 'passed',
                                'total': len(rows), **counts, 'checks': rows}))
    return path


def run(tmp_path, capsys, **overrides):
    assert status.main([str(report(tmp_path, **overrides))]) == 0
    return capsys.readouterr().out


def line(text, prefix):
    return next(row for row in text.splitlines() if row.startswith(prefix))


def test_requirement_data_matches_evaluator_checks():
    assert status.problems(DATA, CHECKS) == []


def test_unknown_check_name_is_reported():
    broken = json.loads(json.dumps(DATA))
    broken['acceptanceCriteria']['AC-02']['checks'].append('scenario-99')
    assert status.problems(broken, CHECKS) == ['AC-02 refers to unknown check scenario-99']


def test_passing_run_distinguishes_mapped_checks_from_requirement_completion(tmp_path, capsys):
    out = run(tmp_path, capsys)
    assert 'REQ-01 - Validate, store and confirm events | Status: verified for mapped checks' in out
    assert 'AC-01 (20/20 checks passed)' in out
    assert 'Status: partial' in line(out, 'REQ-03')
    assert 'Status: not verified by this run' in line(out, 'REQ-06')
    assert 'Implemented: yes' in line(out, '[GET /api/v1/interactions/{interactionId}/report]')
    rows = out.splitlines()
    report_line = rows.index(line(out, '[GET /api/v1/interactions/{interactionId}/report]'))
    assert 'not exercised by this run' in rows[report_line + 1]
    assert 'Implemented: yes' in line(out, '[GET /api/v1/interactions/{interactionId}]')


def test_operation_counts_split_success_and_error_checks(tmp_path, capsys):
    out = run(tmp_path, capsys)
    lines = out.splitlines()
    events = lines[lines.index(line(out, '[POST /api/v1/events]')) + 1]
    assert events == 'Success responses conform: yes (6/6 checks) | Error responses conform: yes (16/16 checks)'


def test_failed_check_makes_requirement_partial_and_operation_nonconforming(tmp_path, capsys):
    out = run(tmp_path, capsys, **{'scenario-10': 'failed'})
    assert 'failing checks: scenario-10' in out
    assert 'REQ-04 - Store duplicates once, reject conflicting event IDs | Status: partial' in out
    assert 'Error responses conform: no (1 of 16 checks failed: scenario-10)' in out


def test_unrun_checks_are_never_counted_as_conforming(tmp_path, capsys):
    out = run(tmp_path, capsys, **{name: 'unrun' for name in ('scenario-30', 'scenario-31', 'final-cleanup')})
    assert 'Status: partial' in line(out, 'REQ-10')
    lines = out.splitlines()
    reset = lines[lines.index(line(out, '[POST /api/v1/test/reset]')) + 1]
    assert reset.startswith('Success responses conform: not verified')


def test_unreadable_report_exits_with_configuration_error(tmp_path, capsys):
    assert status.main([str(tmp_path / 'missing.json')]) == 2
    assert 'Could not read input' in capsys.readouterr().err


def test_timeline_profile_is_only_counted_when_its_checks_are_in_the_run():
    criterion = DATA['acceptanceCriteria']['AC-03']
    assert status.criterion_checks(criterion, CHECKS) == []
    extended = status.evaluator_checks(include_timeline=True)
    names = status.criterion_checks(criterion, extended)
    assert names and all(name.startswith('phase4-timeline-') for name in names)
    assert status.problems(DATA, extended) == []


def test_record_checks_only_count_the_exercised_parts_of_review_and_correction_criteria():
    extended = status.evaluator_checks(include_records=True)
    assert status.problems(DATA, extended) == []
    for ac in ('AC-05', 'AC-07'):
        assert status.criterion_checks(DATA['acceptanceCriteria'][ac], CHECKS) == []
        assert status.criterion_checks(DATA['acceptanceCriteria'][ac], extended)
    req5 = next(req for req in DATA['requirements'] if req['id'] == 'REQ-05')
    req9 = next(req for req in DATA['requirements'] if req['id'] == 'REQ-09')
    assert not req5['missing'] and not req9['missing']  # Confirmed Phase 4 baseline; current-run profile counts remain scoped.
    assert DATA['acceptanceCriteria']['AC-10']['checks'] == []
    req13 = next(req for req in DATA['requirements'] if req['id'] == 'REQ-13')
    assert req13['missing']  # A plan cannot mark performance acceptance complete.


def test_report_checks_are_in_the_optional_profile_and_match_the_report_operation():
    extended = status.evaluator_checks(include_reports=True)
    assert status.problems(DATA, extended) == []
    report_checks = [c for c in extended if c['path'].endswith('/report')]
    assert any(c['expectedStatus'] == 200 for c in report_checks)
    assert {c['expectedStatus'] for c in report_checks} >= {200, 401, 404}
    assert all(status.operation_path(c['path']) == '/api/v1/interactions/{interactionId}/report' for c in report_checks)
    assert any(name.startswith('phase4-reports-') for name in status.criterion_checks(DATA['acceptanceCriteria']['AC-05'], extended))


def test_local_reliability_evidence_is_distinguished_from_remote_run(tmp_path, capsys):
    out = run(tmp_path, capsys)
    assert 'local/CI evidence, not verified by this evaluator run' in line(out, 'REQ-12')
    assert 'independent Uvicorn restart checks' in line(out, 'REQ-09')


def test_historical_storage_evidence_does_not_verify_an_empty_run():
    req = next(item for item in DATA['requirements'] if item['id'] == 'REQ-08')
    entry = status.requirement_entry(req, DATA, CHECKS, {})[0]
    assert 'Status: not verified by this run' in entry
    assert 'not part of this run' in entry
