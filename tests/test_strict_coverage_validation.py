"""Regression tests for the optional own-team release coverage gate."""
import copy
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('strict_coverage_checker', ROOT / 'tools/check_testing_interface.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


@pytest.fixture
def example():
    code = {'covered': 12, 'total': 40, 'basis': 'Observed source lines'}
    model = {'covered': 1, 'total': 20, 'basis': 'Design requirements phase6-design-v1'}
    report = {
        'results': [
            {'test_id': 'authentication-events-none', 'outcome': 'pass'},
            {'test_id': 'authentication-events-invalid', 'outcome': 'fail'},
        ],
        'coverage': {'code': copy.deepcopy(code), 'model': model},
    }
    return report, code


def test_strict_accepts_consistent_counts_and_later_hits(example):
    report, code = example
    code['covered'] += 1
    assert checker.strict_coverage_problems(report, code) == []


@pytest.mark.parametrize('field', ['tester', 'system', 'model'])
def test_strict_rejects_unmeasured_coverage(example, field):
    report, code = example
    measure = {'tester': report['coverage']['code'], 'system': code, 'model': report['coverage']['model']}[field]
    measure.update(covered=None, total=None)
    assert checker.strict_coverage_problems(report, code)


def test_strict_rejects_inconsistent_code_counts(example):
    report, code = example
    code['covered'] -= 1
    assert checker.strict_coverage_problems(report, code)
    code['covered'] += 1
    code['total'] += 1
    assert checker.strict_coverage_problems(report, code)


def test_strict_rejects_model_inflation_and_excludes_errors(example):
    report, code = example
    report['results'][0]['outcome'] = 'error'
    assert checker.strict_coverage_problems(report, code)
    report['coverage']['model']['covered'] = 0
    assert not checker.strict_coverage_problems(report, code)
    report['coverage']['model']['basis'] = 'old inventory'
    assert checker.strict_coverage_problems(report, code)


def test_strict_does_not_change_generic_nullable_measure_format():
    assert checker.measure_problems('code', {'covered': None, 'total': None, 'basis': 'Unavailable'}) == []


def test_strict_cli_rejects_null_own_team_counts_but_normal_mode_accepts(tmp_path):
    import httpx
    tester, target, sid = 'https://tester.example', 'https://target.example', 'suite'
    unknown = {'covered': None, 'total': None, 'basis': 'Unavailable'}
    report = {'session_id': sid, 'target_url': target,
              'results': [{'test_id': 'smoke', 'outcome': 'pass', 'message': 'OK'}],
              'coverage': {name: dict(unknown) for name in ('code', 'model', 'component', 'system')}}

    def respond(request):
        if request.url.path == '/test/setup':
            return httpx.Response(201, json={'session_id': sid})
        if request.url.host == 'target.example':
            return httpx.Response(200, json={'session_id': sid, 'coverage': {'code': unknown}})
        return httpx.Response(200, json=report)

    args = ['--tester', tester, '--target', target, '--allow-test-reset', '--same-team',
            '--require-pass', '--report', str(tmp_path / 'result.json')]
    assert checker.main(args, transport=httpx.MockTransport(respond)) == 0
    assert checker.main(args + ['--strict-coverage'], transport=httpx.MockTransport(respond)) == 1


def test_strict_cli_rejects_cross_team_before_network(tmp_path):
    import httpx
    def unexpected(_request):
        pytest.fail('Invalid strict configuration must not issue a network request')
    assert checker.main(['--tester', 'https://tester.example', '--target', 'https://target.example',
                         '--strict-coverage', '--allow-test-reset', '--report', str(tmp_path / 'out.json')],
                        transport=httpx.MockTransport(unexpected)) == 2
