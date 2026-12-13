"""Coverage evidence must describe observed execution and the requested session."""
import importlib.util
import sys

import httpx
from fastapi.testclient import TestClient

from traceai import line_coverage
from traceai.config import Settings
from traceai.main import create_app
from traceai.testing_interface import code_coverage


def test_unexecuted_module_branch_gets_no_coverage_credit(tmp_path, monkeypatch):
    source = tmp_path / 'coverage_fixture.py'
    source.write_text('flag = False\nif flag:\n    never_executed = 1\nran = 1\n')
    spec = importlib.util.spec_from_file_location('coverage_fixture', source)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)  # Import happened before the measurement boundary.
    monkeypatch.setattr(line_coverage, '_FILES', {line_coverage._norm(source): source})
    assert line_coverage.start()
    assert not hasattr(module, 'never_executed')
    assert line_coverage.measure()['covered'] == 0


def test_old_session_report_is_preserved_when_a_new_session_starts(monkeypatch):
    # Controlled measurements make attribution independent of incidental framework lines.
    measured = {'covered': 17, 'total': 100}
    resets = []

    def reset(engine):
        resets.append(True)
        if len(resets) > 1:
            measured['covered'] = 3

    monkeypatch.setattr('traceai.testing_interface.reset_events', reset)
    original_measure = line_coverage.measure

    def measurement(*args, **kwargs):
        if args or kwargs:
            return original_measure(*args, **kwargs)
        return dict(measured)

    # Patch the raw counter boundary when available, otherwise the old public counter.
    monkeypatch.setattr(line_coverage, '_counts', lambda: dict(measured), raising=False)
    monkeypatch.setattr(line_coverage, 'measure', measurement)
    settings = Settings(database_url='postgresql+psycopg://unavailable@127.0.0.1:1/unavailable',
                        reset_token='synthetic-reset', test_reset_enabled=True, _env_file=None)
    with TestClient(create_app(settings)) as client:
        headers = {'Authorization': 'Bearer synthetic-reset'}
        assert client.post('/test/setup', headers=headers, json={'session_id': 'first'}).status_code == 201
        first = client.get('/test/report', params={'session_id': 'first'}).json()
        assert line_coverage._recording
        assert client.post('/test/setup', headers=headers, json={'session_id': 'second'}).status_code == 201
        second = client.get('/test/report', params={'session_id': 'second'}).json()
        assert second['coverage']['code']['covered'] == 3
        assert client.get('/test/report', params={'session_id': 'first'}).json() == first


def test_wrong_session_coverage_is_rejected():
    def target(request):
        return httpx.Response(200, json={'session_id': 'wrong-session', 'coverage': {
            'code': {'covered': 7, 'total': 10, 'basis': 'synthetic source lines'}}})

    with httpx.Client(transport=httpx.MockTransport(target)) as client:
        result = code_coverage(client, 'https://synthetic.invalid', 'expected-session')
    assert result['covered'] is None and result['total'] is None


def test_observed_lines_count_but_an_unexecuted_branch_does_not(tmp_path, monkeypatch):
    source = tmp_path / 'observed_fixture.py'
    source.write_text('flag = False\nif flag:\n    never_executed = 1\nran = 1\n')
    monkeypatch.setitem(line_coverage._FILES, line_coverage._norm(source), source)
    assert line_coverage.start()
    namespace = {}
    exec(compile(source.read_text(), str(source), 'exec'), namespace)
    observed = {number for path, number in line_coverage._hits if path == line_coverage._norm(source)}
    assert observed == {1, 2, 4}
    assert 'never_executed' not in namespace


def test_unread_session_is_frozen_before_next_setup_resets_data(monkeypatch):
    measured = {'covered': 17, 'total': 100}
    resets = []

    def reset(engine):
        resets.append(True)
        if len(resets) > 1:
            measured['covered'] = 3

    monkeypatch.setattr('traceai.testing_interface.reset_events', reset)
    monkeypatch.setattr(line_coverage, '_counts', lambda: dict(measured))
    settings = Settings(database_url='postgresql+psycopg://unavailable@127.0.0.1:1/unavailable',
                        reset_token='synthetic-reset', test_reset_enabled=True, _env_file=None)
    with TestClient(create_app(settings)) as client:
        headers = {'Authorization': 'Bearer synthetic-reset'}
        assert client.post('/test/setup', headers=headers, json={'session_id': 'unread'}).status_code == 201
        assert client.post('/test/setup', headers=headers, json={'session_id': 'next'}).status_code == 409
        assert len(resets) == 1
        client.get('/test/report', params={'session_id': 'unread'})
        assert client.post('/test/setup', headers=headers, json={'session_id': 'next'}).status_code == 201
        old = client.get('/test/report', params={'session_id': 'unread'}).json()
        new = client.get('/test/report', params={'session_id': 'next'}).json()
        assert old['coverage']['code']['covered'] == 17
        assert new['coverage']['code']['covered'] == 3
