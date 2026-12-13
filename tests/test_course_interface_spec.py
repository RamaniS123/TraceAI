"""Regressions for the supplied course cross-team testing interface rules."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading

from fastapi.testclient import TestClient
import httpx
import pytest
import yaml
from jsonschema import Draft202012Validator

from traceai import line_coverage
from traceai.config import Settings
from traceai.main import create_app
from traceai.testing_interface import forwarded_error, own_system

ROOT = Path(__file__).parents[1]
RESET = {'Authorization': 'Bearer synthetic-reset'}
API = {'Authorization': 'Bearer synthetic-api'}


def app():
    return create_app(Settings(database_url='postgresql+psycopg://unavailable@127.0.0.1:1/unavailable',
                               api_token='synthetic-api', reset_token='synthetic-reset',
                               test_reset_enabled=True, _env_file=None))


def test_system_report_is_read_only_and_later_requests_update_coverage(monkeypatch):
    measured = {'covered': 4, 'total': 100}
    monkeypatch.setattr('traceai.testing_interface.reset_events', lambda engine: None)
    monkeypatch.setattr(line_coverage, '_counts', lambda: dict(measured))
    with TestClient(app()) as client:
        assert client.post('/test/setup', headers=RESET, json={'session_id': 'one'}).status_code == 201
        first = client.get('/test/report', params={'session_id': 'one'}).json()
        assert line_coverage._recording
        assert client.get('/test/report', params={'session_id': 'one'}).json() == first
        # A new project call makes the session active again, even after reporting.
        assert client.post('/api/v1/events', headers={**API, 'Content-Type': 'application/json'}, content=b'{').status_code == 400
        measured['covered'] = 9
        assert client.post('/test/setup', headers=RESET, json={'session_id': 'two'}).status_code == 409
        later = client.get('/test/report', params={'session_id': 'one'}).json()
        assert later['coverage']['code']['covered'] == 9
        assert line_coverage._recording
        assert client.post('/test/setup', headers=RESET, json={'session_id': 'two'}).status_code == 201
        measured['covered'] = 2
        assert client.get('/test/report', params={'session_id': 'one'}).json() == later


def test_setup_cannot_reset_an_inflight_project_request(monkeypatch):
    started, release = threading.Event(), threading.Event()
    resets = []
    monkeypatch.setattr('traceai.testing_interface.reset_events', lambda engine: resets.append(True))

    def history(engine, interaction):
        started.set()
        assert release.wait(5)
        return {'interactionId': interaction, 'status': 'in_progress', 'events': [], 'warnings': []}

    monkeypatch.setattr('traceai.main.get_interaction', history)
    with TestClient(app()) as client, ThreadPoolExecutor(max_workers=1) as pool:
        assert client.post('/test/setup', headers=RESET, json={'session_id': 'one'}).status_code == 201
        client.get('/test/report', params={'session_id': 'one'})
        pending = pool.submit(client.get, '/api/v1/interactions/example', headers=API)
        try:
            assert started.wait(3)
            assert client.post('/test/setup', headers=RESET, json={'session_id': 'two'}).status_code == 409
            assert len(resets) == 1
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 200
        client.get('/test/report', params={'session_id': 'one'})
        assert client.post('/test/setup', headers=RESET, json={'session_id': 'two'}).status_code == 201


@pytest.mark.parametrize('status,source', [(400, 'system'), (409, 'system'), (500, 'system'), (503, 'communication')])
def test_conforming_setup_problem_is_forwarded_unchanged(status, source):
    body = {'message': 'Could not initialize the session database.', 'source': source}
    response = forwarded_error(httpx.Response(status, json=body))
    assert response.status_code == status
    assert json.loads(response.body) == body


def test_tester_reserves_target_until_suite_finishes(monkeypatch):
    target = 'https://peer.test'
    monkeypatch.setenv('TRACEAI_TESTER_ALLOWED_TARGETS', json.dumps([target]))
    application = app()
    seen = []

    def remote(request):
        seen.append(request)
        if request.url.path == '/test/setup':
            return httpx.Response(201, json={'session_id': json.loads(request.content)['session_id']})
        if request.url.path == '/test/report':
            return httpx.Response(200, json={'session_id': request.url.params['session_id'], 'coverage': {
                'code': {'covered': None, 'total': None, 'basis': 'Unavailable on synthetic peer'}}})
        return httpx.Response(503, json={'error': {'code': 'STORAGE_UNAVAILABLE', 'message': 'Synthetic failure'}})

    application.state.tester_transport = httpx.MockTransport(remote)
    with TestClient(application) as client:
        first = client.post('/tester/test/setup', json={'target_url': target})
        assert first.status_code == 201
        count = len(seen)
        assert client.post('/tester/test/setup', json={'target_url': target}).status_code == 409
        assert len(seen) == count
        report = client.post('/tester/test/run', json=first.json())
        assert report.status_code == 200
        assert 'model' not in report.json()['coverage']
        assert client.post('/tester/test/setup', json={'target_url': target}).status_code == 201


def test_same_host_different_system_path_does_not_imply_same_team(monkeypatch):
    monkeypatch.setenv('TRACEAI_PUBLIC_URL', 'https://shared.test/our-system')
    assert own_system('https://shared.test/our-system/')
    assert not own_system('https://shared.test/peer-system')


def test_openapi_distinguishes_own_and_cross_team_reports():
    document = yaml.safe_load((ROOT/'docs/testing-interface.openapi.yaml').read_text())
    measure = {'covered': None, 'total': None, 'basis': 'Unavailable in fixture'}
    report = {'session_id': 'one', 'target_url': 'https://synthetic.test', 'results': [],
              'coverage': {name: measure for name in ('code', 'component', 'system')}}
    def validator(name):
        return Draft202012Validator({'components': document['components'], **document['components']['schemas'][name]})
    assert validator('CrossTeamSuiteReport').is_valid(report)
    assert not validator('OwnTeamSuiteReport').is_valid(report)
    report['coverage']['model'] = measure
    assert validator('OwnTeamSuiteReport').is_valid(report)
    assert not validator('CrossTeamSuiteReport').is_valid(report)
