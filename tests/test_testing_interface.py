"""Course testing interface: tester and system /test endpoints, without a database or network."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from traceai.config import Settings
from traceai.main import create_app

TARGET = 'https://target.test/system'
OUTCOMES = {'pass', 'fail', 'error', 'skip'}


def settings(**changes):
    values = dict(database_url='postgresql+psycopg://unavailable@127.0.0.1:1/unavailable',
                  api_token='synthetic-api-secret', reset_token='synthetic-reset-secret',
                  test_reset_enabled=True, _env_file=None)
    return Settings(**{**values, **changes})


@pytest.fixture(autouse=True)
def no_public_url(monkeypatch):
    monkeypatch.setenv('TRACEAI_TESTER_ALLOWED_TARGETS', json.dumps([TARGET]))
    for name in ('TRACEAI_PUBLIC_URL', 'RENDER_EXTERNAL_URL', 'TRACEAI_TESTER_TARGET_TOKENS'):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def seen():
    return []


@pytest.fixture
def client(seen):
    """Tester wired to a fake target whose setup works and whose project API is down."""
    def target(request):
        seen.append(request)
        if request.url.path == '/system/test/setup':
            return httpx.Response(201, json={'session_id': json.loads(request.content)['session_id']})
        if request.url.path == '/system/test/report':
            return httpx.Response(200, json={'session_id': request.url.params['session_id'], 'coverage': {
                'code': {'covered': 12, 'total': 40, 'basis': 'Source lines in the synthetic target'}}})
        return httpx.Response(503, json={'error': {'code': 'STORAGE_UNAVAILABLE', 'message': 'Down.'}})
    app = create_app(settings())
    app.state.tester_transport = httpx.MockTransport(target)
    with TestClient(app) as test_client:
        yield test_client


def setup_session(client):
    response = client.post('/tester/test/setup', json={'target_url': TARGET})
    assert response.status_code == 201, response.text
    return response.json()['session_id']


def assert_error_body(response, status, source):
    assert response.status_code == status
    body = response.json()
    assert body['source'] == source and isinstance(body['message'], str) and body['message']


@pytest.mark.parametrize('body', [None, {}, {'target_url': ''}, {'target_url': 'ftp://x.test'},
                                  {'target_url': 'https://x.test/?a=1'}, {'target_url': 'https://u:p@x.test'}])
def test_tester_setup_rejects_invalid_requests(client, body):
    response = client.post('/tester/test/setup', json=body) if body is not None else \
        client.post('/tester/test/setup', content=b'not json', headers={'Content-Type': 'application/json'})
    assert_error_body(response, 400, 'tester')


def test_full_session_returns_well_formed_report(client):
    session_id = setup_session(client)
    assert client.get('/tester/test/report', params={'session_id': session_id}).status_code == 409
    response = client.post('/tester/test/run', json={'session_id': session_id})
    assert response.status_code == 200
    report = response.json()
    assert report['session_id'] == session_id and report['target_url'] == TARGET
    ids = [row['test_id'] for row in report['results']]
    assert len(ids) == len(set(ids)) == 42 and all(ids)
    for row in report['results']:
        assert row['outcome'] in OUTCOMES and row['message']
        if row['outcome'] == 'error':
            assert row['source'] in {'tester', 'system', 'communication', 'unknown'}
    assert any(row['outcome'] == 'error' and row['source'] == 'system' for row in report['results'])
    assert report['coverage']['code'] == {'covered': 12, 'total': 40, 'basis': 'Source lines in the synthetic target'}
    assert 'model' not in report['coverage']
    for name in ('component', 'system'):
        measure = report['coverage'][name]
        assert 0 <= measure['covered'] <= measure['total'] and measure['basis']
    assert report['coverage']['component'] == {**report['coverage']['component'], 'covered': 4, 'total': 5}
    assert client.get('/tester/test/report', params={'session_id': session_id}).json() == report


def test_session_runs_once_and_unknown_sessions_are_404(client):
    session_id = setup_session(client)
    assert client.post('/tester/test/run', json={'session_id': session_id}).status_code == 200
    assert_error_body(client.post('/tester/test/run', json={'session_id': session_id}), 409, 'tester')
    assert_error_body(client.post('/tester/test/run', json={'session_id': 'missing'}), 404, 'tester')
    assert_error_body(client.get('/tester/test/report', params={'session_id': 'missing'}), 404, 'tester')
    assert_error_body(client.post('/tester/test/run', json={}), 400, 'tester')


def test_system_setup_error_is_forwarded_and_no_session_is_created():
    def target(request):
        return httpx.Response(409, json={'message': 'Session exists.', 'source': 'system'})
    app = create_app(settings())
    app.state.tester_transport = httpx.MockTransport(target)
    with TestClient(app) as client:
        response = client.post('/tester/test/setup', json={'target_url': TARGET})
        assert response.json() == {'message': 'Session exists.', 'source': 'system'}
        assert response.status_code == 409
        assert app.state.tester_sessions == {}


def test_unreachable_target_is_a_communication_error():
    def target(request):
        raise httpx.ConnectError('refused')
    app = create_app(settings())
    app.state.tester_transport = httpx.MockTransport(target)
    with TestClient(app) as client:
        assert_error_body(client.post('/tester/test/setup', json={'target_url': TARGET}), 500, 'communication')


def test_tokens_are_sent_only_to_the_configured_own_origin(client, seen, monkeypatch):
    setup_session(client)
    assert all('authorization' not in request.headers for request in seen)
    assert client.post('/tester/test/run', json={'session_id': next(iter(client.app.state.tester_sessions))}).status_code == 200
    monkeypatch.setenv('TRACEAI_PUBLIC_URL', 'https://target.test')
    seen.clear()
    setup_session(client)
    assert seen[0].headers['authorization'] == 'Bearer synthetic-reset-secret'


def test_system_setup_requires_reset_token_and_valid_body():
    with TestClient(create_app(settings())) as client:
        body = {'session_id': 'run-1', 'setup': {}}
        assert_error_body(client.post('/test/setup', json=body), 401, 'system')
        assert_error_body(client.post('/test/setup', json=body, headers={'Authorization': 'Bearer synthetic-api-secret'}), 401, 'system')
        reset = {'Authorization': 'Bearer synthetic-reset-secret'}
        assert_error_body(client.post('/test/setup', json={'setup': {}}, headers=reset), 400, 'system')
        # Storage is unreachable here, so preparation fails safely and no session is kept.
        assert_error_body(client.post('/test/setup', json=body, headers=reset), 500, 'system')
        assert_error_body(client.get('/test/report', params={'session_id': 'run-1'}), 404, 'system')
        assert_error_body(client.get('/test/report'), 400, 'system')


def test_system_setup_respects_disabled_reset():
    with TestClient(create_app(settings(test_reset_enabled=False))) as client:
        response = client.post('/test/setup', json={'session_id': 'run-1', 'setup': {}},
                               headers={'Authorization': 'Bearer synthetic-reset-secret'})
        assert_error_body(response, 403, 'system')


@pytest.mark.phase4
def test_timeline_profile_is_available_without_changing_default_phase3_suite(client, monkeypatch):
    monkeypatch.setenv('TRACEAI_TEST_TIMELINE_ENABLED', 'true')
    sid = setup_session(client)
    response = client.post('/tester/test/run', json={'session_id': sid})
    assert response.status_code == 200
    report = response.json()
    assert len(report['results']) == 68
    assert any(row['test_id'].startswith('phase4-timeline-') for row in report['results'])
    # Scope is exercised, not passed: this fixture's target intentionally returns 503.
    assert report['coverage']['system']['covered'] == 7
    assert report['coverage']['system']['total'] == 11


@pytest.mark.phase4
def test_records_profile_includes_prior_timeline_checks_and_partial_coverage(client, monkeypatch):
    monkeypatch.setenv('TRACEAI_TEST_RECORDS_ENABLED', 'true')
    sid = setup_session(client)
    response = client.post('/tester/test/run', json={'session_id': sid})
    assert response.status_code == 200
    report = response.json()
    assert len(report['results']) == 99
    assert any(row['test_id'].startswith('phase4-timeline-') for row in report['results'])
    assert any(row['test_id'].startswith('phase4-records-') for row in report['results'])
    # This mocked target fails requests. Coverage still means exercised scope only.
    assert report['coverage']['system']['covered'] == 9
    assert report['coverage']['system']['total'] == 11


@pytest.mark.phase4
def test_audit_profile_exercises_all_five_operations_without_changing_report_protocol(client, monkeypatch):
    monkeypatch.setenv('TRACEAI_PUBLIC_URL', TARGET)
    monkeypatch.setenv('TRACEAI_TEST_REPORTS_ENABLED', 'true')
    sid = setup_session(client)
    response = client.post('/tester/test/run', json={'session_id': sid})
    assert response.status_code == 200
    report = response.json()
    assert len(report['results']) == 126
    assert any(row['test_id'].startswith('phase4-reports-') for row in report['results'])
    assert report['coverage']['component']['covered'] == report['coverage']['component']['total'] == 5
    assert report['coverage']['system']['covered'] == 9
    # Synthetic 503 errors prevent evaluation of the mapped design requirements.
    assert report['coverage']['model'] == {**report['coverage']['model'], 'covered': 0, 'total': 20}
    assert client.get('/tester/test/report', params={'session_id': sid}).json() == report


@pytest.mark.phase4
@pytest.mark.parametrize('covered,total',[(True,1),(None,4),(3,None),(5,2)])
def test_peer_code_coverage_is_normalized_to_valid_unknown_measure(client,covered,total):
    from traceai.testing_interface import code_coverage
    def target(request):
        return httpx.Response(200,json={'coverage':{'code':{'covered':covered,'total':total,'basis':'Source lines'}}})
    with httpx.Client(transport=httpx.MockTransport(target)) as http:
        value=code_coverage(http,TARGET,'session')
    assert value['covered'] is None and value['total'] is None and value['basis']


@pytest.mark.phase4
@pytest.mark.parametrize('extended,total,profile',[(False,42,'phase3'),(True,126,'phase4-reports')])
def test_tester_base_describes_active_profile_without_access_secrets(client,monkeypatch,extended,total,profile):
    for name in ('TRACEAI_TEST_TIMELINE_ENABLED','TRACEAI_TEST_RECORDS_ENABLED','TRACEAI_TEST_REPORTS_ENABLED'):
        monkeypatch.delenv(name,raising=False)
    if extended:monkeypatch.setenv('TRACEAI_TEST_REPORTS_ENABLED','true')
    for path in ('/tester','/tester/'):
        response=client.get(path)
        assert response.status_code==200
        assert response.json()['planned_checks']==total and response.json()['profile']==profile
        assert 'synthetic-api-secret' not in response.text and 'synthetic-reset-secret' not in response.text


@pytest.mark.phase4
def test_run_budget_retains_partial_report_and_accounts_for_unrun_checks(client,monkeypatch):
    monkeypatch.setenv('TRACEAI_PUBLIC_URL', TARGET)
    monkeypatch.setenv('TRACEAI_TEST_REPORTS_ENABLED','true')
    sid=setup_session(client)
    clock=iter([0,241])
    monkeypatch.setattr('traceai.testing_interface.monotonic',lambda:next(clock))
    response=client.post('/tester/test/run',json={'session_id':sid})
    assert response.status_code==500
    report=client.get('/tester/test/report',params={'session_id':sid}).json()
    assert len(report['results'])==126
    assert report['results'][0]['outcome']=='error'
    assert all(row['outcome']=='skip' for row in report['results'][1:])
    assert report['coverage']['system']['covered'] is None
    assert report['coverage']['model']['covered'] is None and report['coverage']['model']['basis']


@pytest.mark.parametrize('target', [
    'http://127.0.0.1:8000', 'http://169.254.169.254',
    'https://target.test.evil.test', 'https://target.test:8443', 'http://target.test',
])
def test_unapproved_targets_never_reach_network(client, seen, target):
    response = client.post('/tester/test/setup', json={'target_url': target})
    assert_error_body(response, 403, 'tester')
    assert seen == []


def test_target_policy_fails_closed(client, seen, monkeypatch):
    monkeypatch.setenv('TRACEAI_TESTER_ALLOWED_TARGETS', 'invalid-json')
    assert client.post('/tester/test/setup', json={'target_url': TARGET}).status_code == 403
    assert seen == []


def test_credential_map_approves_peer(client, monkeypatch):
    monkeypatch.delenv('TRACEAI_TESTER_ALLOWED_TARGETS')
    monkeypatch.setenv('TRACEAI_TESTER_TARGET_TOKENS', json.dumps({'https://target.test': {'api': 'peer-key'}}))
    setup_session(client)


def test_setup_redirect_is_not_followed(client, seen):
    def redirect(request):
        seen.append(request)
        return httpx.Response(307, headers={'Location': 'http://169.254.169.254/'})
    client.app.state.tester_transport = httpx.MockTransport(redirect)
    response = client.post('/tester/test/setup', json={'target_url': TARGET})
    assert response.status_code == 500  # Redirect is not a conforming setup error.
    assert len(seen) == 1


def test_model_coverage_uses_versioned_design_requirements_and_complete_check_mappings():
    from traceai.testing_interface import DESIGN, MODEL_REQUIREMENTS, load_tool, model_coverage
    runner = load_tool('run_phase3_api_tests')
    assert DESIGN['version'] == 'phase6-design-v1'
    assert len({item['id'] for item in MODEL_REQUIREMENTS}) == len(MODEL_REQUIREMENTS) == 20
    full = runner.planned_checks(runner.ROOT, include_reports=True)
    known = {check['name'] for check in full}
    assert all(set(item['checks']).issubset(known) for item in MODEL_REQUIREMENTS)
    assert model_coverage([])['covered'] == 0
    assert model_coverage(full)['covered'] == 17
    assert model_coverage(full + full)['covered'] == 17
    assert model_coverage([{'name': 'authentication-events-none'}])['covered'] == 0
    assert DESIGN['mapping_url'] in model_coverage(full)['basis']


def test_system_report_returns_measured_line_coverage_after_setup(monkeypatch):
    from traceai import line_coverage
    monkeypatch.setattr('traceai.testing_interface.reset_events', lambda engine: None)
    with TestClient(create_app(settings())) as client:
        reset = {'Authorization': 'Bearer synthetic-reset-secret'}
        assert client.post('/test/setup', json={'session_id': 'run-1', 'setup': {}}, headers=reset).status_code == 201
        client.get('/health')
        code = client.get('/test/report', params={'session_id': 'run-1'}).json()['coverage']['code']
    if code['covered'] is None:  # Another tool (e.g. a coverage run) owns sys.monitoring.
        assert code['basis'] and code['total'] is None
        return
    assert code['basis'] == line_coverage.BASIS
    assert isinstance(code['covered'], int) and isinstance(code['total'], int)
    assert 0 < code['covered'] < code['total']


def test_line_coverage_counts_only_package_lines_and_restarts_per_session():
    from traceai import line_coverage
    if not line_coverage.start():
        pytest.skip('sys.monitoring tool IDs are in use')
    from traceai.requests import unique_object
    first = line_coverage.measure()
    unique_object([('a', 1)])  # Package lines executed after start are counted.
    after = line_coverage.measure()
    assert after['total'] == first['total'] and after['covered'] > first['covered']
    assert all(path in line_coverage._FILES for path, _ in line_coverage._hits)
    assert line_coverage.start() and line_coverage.measure()['covered'] <= line_coverage.measure()['total']


def test_abandoned_ready_tester_session_expires(client, seen, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr('traceai.testing_interface.session_clock', lambda: now[0])
    sid = setup_session(client)
    assert_error_body(client.post('/tester/test/setup', json={'target_url': TARGET}), 409, 'tester')
    before = len(seen)
    now[0] += client.app.state.settings.test_session_ttl_seconds
    assert_error_body(client.post('/tester/test/run', json={'session_id': sid}), 404, 'tester')
    assert_error_body(client.get('/tester/test/report', params={'session_id': sid}), 404, 'tester')
    assert setup_session(client) != sid
    assert len(seen) == before + 1


def test_active_tester_limit_rejects_before_outbound_setup(client, seen, monkeypatch):
    second = 'https://second.test/system'
    third = 'https://third.test/system'
    monkeypatch.setenv('TRACEAI_TESTER_ALLOWED_TARGETS', json.dumps([TARGET, second, third]))
    setup_session(client)
    assert client.post('/tester/test/setup', json={'target_url': second}).status_code == 201
    assert_error_body(client.post('/tester/test/setup', json={'target_url': third}), 409, 'tester')
    assert len(seen) == 2


def test_setup_rate_limit_uses_bounded_window(client, seen, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr('traceai.testing_interface.session_clock', lambda: now[0])
    client.app.state.settings.tester_setup_limit_per_minute = 1
    sid = setup_session(client)
    assert client.post('/tester/test/run', json={'session_id': sid}).status_code == 200
    before = len(seen)
    assert_error_body(client.post('/tester/test/setup', json={'target_url': TARGET}), 409, 'tester')
    assert len(seen) == before
    now[0] += 60
    assert setup_session(client) != sid


def test_completed_reports_expire_and_history_is_bounded(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr('traceai.testing_interface.session_clock', lambda: now[0])
    client.app.state.settings.test_session_limit = 2
    def finish():
        sid = setup_session(client)
        assert client.post('/tester/test/run', json={'session_id': sid}).status_code == 200
        return sid
    first, second = finish(), finish()
    assert client.get('/tester/test/report', params={'session_id': first}).status_code == 200
    third = finish()
    assert_error_body(client.get('/tester/test/report', params={'session_id': first}), 404, 'tester')
    assert client.get('/tester/test/report', params={'session_id': second}).status_code == 200
    assert len(client.app.state.tester_sessions) == 2
    now[0] += client.app.state.settings.test_report_ttl_seconds
    assert_error_body(client.get('/tester/test/report', params={'session_id': third}), 404, 'tester')
    assert not client.app.state.tester_sessions


def test_running_tester_session_is_not_expired(client, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr('traceai.testing_interface.session_clock', lambda: now[0])
    sid = setup_session(client)
    with client.app.state.tester_lock:
        client.app.state.tester_sessions[sid]['status'] = 'running'
    now[0] += 100000
    assert_error_body(client.get('/tester/test/report', params={'session_id': sid}), 409, 'tester')
    assert_error_body(client.post('/tester/test/setup', json={'target_url': TARGET}), 409, 'tester')
    assert sid in client.app.state.tester_sessions


def test_system_lease_recovers_without_expiring_inflight_project_traffic(monkeypatch):
    from traceai import line_coverage
    now = [1000.0]
    resets = []
    monkeypatch.setattr('traceai.testing_interface.session_clock', lambda: now[0])
    monkeypatch.setattr('traceai.testing_interface.reset_events', lambda engine: resets.append(True))
    with TestClient(create_app(settings())) as client:
        reset = {'Authorization': 'Bearer synthetic-reset-secret'}
        def prepare(sid):
            return client.post('/test/setup', json={'session_id': sid}, headers=reset)
        assert prepare('old').status_code == 201
        key = client.app.state.system_sessions['old']['coverage_key']
        now[0] = client.app.state.system_sessions['old']['expires_at']
        with client.app.state.system_state_lock:
            client.app.state.project_requests = 1
        assert_error_body(prepare('new'), 409, 'system')
        assert len(resets) == 1
        with client.app.state.system_state_lock:
            client.app.state.project_requests = 0
        assert prepare('new').status_code == 201
        assert len(resets) == 2
        assert client.get('/test/report', params={'session_id': 'old'}).status_code == 200
        now[0] += client.app.state.settings.test_report_ttl_seconds
        assert_error_body(client.get('/test/report', params={'session_id': 'old'}), 404, 'system')
        assert key not in line_coverage._snapshots
    line_coverage.stop()


def test_system_history_cap_discards_only_retired_snapshots(monkeypatch):
    from traceai import line_coverage
    monkeypatch.setattr('traceai.testing_interface.reset_events', lambda engine: None)
    with TestClient(create_app(settings(test_session_limit=2))) as client:
        reset = {'Authorization': 'Bearer synthetic-reset-secret'}
        for sid in ('first', 'second', 'third'):
            assert client.post('/test/setup', json={'session_id': sid}, headers=reset).status_code == 201
            if sid == 'first':
                key = client.app.state.system_sessions[sid]['coverage_key']
            assert client.get('/test/report', params={'session_id': sid}).status_code == 200
        assert_error_body(client.get('/test/report', params={'session_id': 'first'}), 404, 'system')
        assert client.get('/test/report', params={'session_id': 'second'}).status_code == 200
        assert client.app.state.system_active_session == 'third'
        assert len(client.app.state.system_sessions) == 2
        assert key not in line_coverage._snapshots
    line_coverage.stop()
