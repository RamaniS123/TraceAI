"""Course cross-team testing interface: system /test endpoints and the deployed tester.

The tester wraps tools/run_phase3_api_tests.py, so the CLI, CI and this service run the
same checks. Tester and system test endpoints use {"message", "source"} error bodies, as
the course testing-interface specification requires.
"""
from collections import deque
import importlib.util
import asyncio
from importlib.resources import files
import json
import os
from pathlib import Path
from secrets import compare_digest
import threading
from time import monotonic, monotonic as session_clock
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from traceai import line_coverage
from traceai.events import reset_events
from traceai.requests import MAX_BODY_BYTES, unique_object

SOURCES = ('tester', 'system', 'communication', 'unknown')
CODE_BASIS = 'Source lines; line monitoring is unavailable in this process'
SETUP_TIMEOUT = 90  # Covers a free-tier cold start of the target system.
RUN_TIMEOUT = 240  # Check budget; final coverage lookup adds at most CHECK_TIMEOUT.
CHECK_TIMEOUT = 30
CLEANUP = {'name': 'final-cleanup', 'method': 'POST', 'path': '/api/v1/test/reset', 'auth': 'reset',
           'body': {'confirm': True}, 'expectedStatus': 200,
           'expectedBody': {'reset': True, 'remainingEvents': 0, 'remainingInteractions': 0}}

system_router = APIRouter()
tester_router = APIRouter()


def problem(status, message, source):
    return JSONResponse(status_code=status, content={'message': message, 'source': source})


async def json_object(request):
    try:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY_BYTES:
                return None
            raw.extend(chunk)
        def reject_constant(value):
            raise ValueError('Non-finite JSON number')
        body = json.loads(bytes(raw).decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
    except Exception:  # Malformed JSON, wrong encoding or an empty body.
        return None
    return body if isinstance(body, dict) else None


def init_state(app):
    app.state.system_sessions = {}
    app.state.system_setup_lock = asyncio.Lock()
    app.state.system_state_lock = threading.Lock()
    app.state.system_active_session = None
    app.state.system_preparing = False
    app.state.project_requests = 0
    app.state.tester_sessions = {}
    app.state.tester_lock = threading.Lock()
    app.state.tester_preparing = set()
    app.state.tester_setup_attempts = deque()
    app.state.tester_transport = None  # Tests inject an httpx.MockTransport here.


def retire_system_session(state, now):
    """Called under system_state_lock, only when no project request is in flight."""
    active = state.system_active_session
    if active is None:
        return
    item = state.system_sessions[active]
    line_coverage.finish(item['coverage_key'])
    item['expires_at'] = now + state.settings.test_report_ttl_seconds
    state.system_active_session = None


def prune_system_sessions(state, now, *, make_room=False):
    """Expire session leases and bound old coverage snapshots under the system lock."""
    active = state.system_active_session
    if (active is not None and not state.project_requests and
            state.system_sessions[active]['expires_at'] <= now):
        retire_system_session(state, now)
    sessions = state.system_sessions
    for sid, item in list(sessions.items()):
        if sid != state.system_active_session and item['status'] == 'ready' and item['expires_at'] <= now:
            line_coverage.forget(item['coverage_key'])
            del sessions[sid]
    if make_room:
        while len(sessions) >= state.settings.test_session_limit:
            # Dict insertion order is oldest-first; never evict an active preparation.
            oldest = next((sid for sid, item in sessions.items()
                           if sid != state.system_active_session and item['status'] == 'ready'), None)
            if oldest is None:
                break
            line_coverage.forget(sessions.pop(oldest)['coverage_key'])


def prune_tester_sessions(state, now, *, make_room=False):
    """Called under tester_lock; never expire a running suite."""
    sessions = state.tester_sessions
    for sid, item in list(sessions.items()):
        if item['status'] != 'running' and item['expires_at'] <= now:
            del sessions[sid]
    if make_room:
        while len(sessions) + len(state.tester_preparing) >= state.settings.test_session_limit:
            oldest = next((sid for sid, item in sessions.items()
                           if item['status'] in ('done', 'aborted')), None)
            if oldest is None:
                break
            del sessions[oldest]


def complete_tester_session(state, session, status, report):
    """Keep terminal reports available for a bounded interval."""
    with state.tester_lock:
        session.update(status=status, report=report,
                       expires_at=session_clock() + state.settings.test_report_ttl_seconds)


class SessionTrafficGuard:
    """Prevent setup from resetting in-flight or unreported project traffic."""

    def __init__(self, app, state):
        self.app, self.state = app, state

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not (scope['path'].startswith('/api/v1/') or scope['path'] == '/health'):
            await self.app(scope, receive, send)
            return
        with self.state.system_state_lock:
            busy = self.state.system_preparing
            if not busy:
                self.state.project_requests += 1
                active = self.state.system_active_session
                if active is not None:
                    self.state.system_sessions[active]['reported'] = False
        if busy:
            await JSONResponse({'error': {'code': 'STORAGE_UNAVAILABLE',
                                        'message': 'Test preparation is in progress.'}}, status_code=503)(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            with self.state.system_state_lock:
                self.state.project_requests -= 1


# ---------------------------------------------------------------- system

@system_router.post('/test/setup', include_in_schema=False)
async def system_setup(request: Request):
    settings = request.app.state.settings
    scheme, _, token = request.headers.get('authorization', '').partition(' ')
    reset = settings.reset_token.get_secret_value() if settings.reset_token else ''
    if not (scheme.lower() == 'bearer' and token and reset and compare_digest(token.encode(), reset.encode())):
        return problem(401, 'System setup requires the reset bearer token.', 'system')
    body = await json_object(request)
    session_id = body.get('session_id') if body else None
    if not isinstance(session_id, str) or not session_id or not isinstance(body.get('setup', {}), dict):
        return problem(400, 'Body must be {"session_id": "<nonempty string>", "setup": {}}.', 'system')
    if not settings.test_reset_enabled:
        return problem(403, 'Test setup is disabled in this environment.', 'system')
    async with request.app.state.system_setup_lock:
        sessions = request.app.state.system_sessions
        with request.app.state.system_state_lock:
            now = session_clock()
            prune_system_sessions(request.app.state, now)
            if session_id in sessions:
                return problem(409, 'This session ID already exists; use a new ID.', 'system')
            active = request.app.state.system_active_session
            if (request.app.state.project_requests or
                    (active is not None and not sessions[active]['reported'])):
                return problem(409, 'The active session must finish its project requests and retrieve coverage before another setup.', 'system')
            # Retire old measurements only after admission; no rejected setup resets data.
            retire_system_session(request.app.state, now)
            prune_system_sessions(request.app.state, now, make_room=True)
            request.app.state.system_preparing = True
            key = str(uuid4())
            sessions[session_id] = {'status': 'preparing', 'coverage_key': key,
                                    'reported': False, 'expires_at': now}
        # Freeze any orphaned process measurement (e.g. an earlier local app instance).
        line_coverage.stop()
        try:
            await run_in_threadpool(reset_events, request.app.state.engine)
        except SQLAlchemyError:
            with request.app.state.system_state_lock:
                del sessions[session_id]
            return problem(500, 'Could not reset the test dataset.', 'system')
        except BaseException:
            with request.app.state.system_state_lock:
                del sessions[session_id]
            raise
        else:
            line_coverage.start(key)
            with request.app.state.system_state_lock:
                sessions[session_id].update(status='ready',
                                            expires_at=session_clock() + settings.test_session_ttl_seconds
                                            + SETUP_TIMEOUT + RUN_TIMEOUT + CHECK_TIMEOUT)
                request.app.state.system_active_session = session_id
        finally:
            with request.app.state.system_state_lock:
                request.app.state.system_preparing = False
    return JSONResponse(status_code=201, content={'session_id': session_id})


@system_router.get('/test/report', include_in_schema=False)
def system_report(request: Request):
    session_id = request.query_params.get('session_id')
    if not session_id:
        return problem(400, 'The session_id query parameter is required.', 'system')
    with request.app.state.system_state_lock:
        prune_system_sessions(request.app.state, session_clock())
        state = request.app.state.system_sessions.get(session_id)
        if state is None:
            return problem(404, 'Unknown session.', 'system')
        if state['status'] != 'ready':
            return problem(409, 'Session preparation is still in progress.', 'system')
        counts = line_coverage.read(state['coverage_key'])
        if (request.app.state.system_active_session == session_id
                and not request.app.state.project_requests):
            state['reported'] = True
    code = ({**counts, 'basis': line_coverage.BASIS} if counts
            else {'covered': None, 'total': None, 'basis': CODE_BASIS})
    return {'session_id': session_id, 'coverage': {'code': code}}


# ---------------------------------------------------------------- tester

def asset_root():
    return Path(os.environ.get('TRACEAI_ASSET_ROOT') or Path.cwd())


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, asset_root() / 'tools' / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def origin(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}'.lower()


def own_system(target_url):
    """Team identity comes from the configured system base URL, not an approved peer."""
    own = os.environ.get('TRACEAI_PUBLIC_URL') or os.environ.get('RENDER_EXTERNAL_URL')
    return bool(own and valid_target(own) and origin(own) == origin(target_url)
                and urlsplit(own).path.rstrip('/') == urlsplit(target_url).path.rstrip('/'))


def valid_target(url):
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return False
    return (parts.scheme in ('http', 'https') and bool(parts.hostname) and not parts.username
            and not parts.password and not parts.query and not parts.fragment)


def allowed_target(target_url):
    """Only operator-approved origins may receive tester requests, including resets.

    Credential-map keys approve existing peers; the explicit list supports peers
    without authentication. Approval trusts all paths and DNS for that origin.
    """
    approved = []
    own = os.environ.get('TRACEAI_PUBLIC_URL') or os.environ.get('RENDER_EXTERNAL_URL')
    if own:
        approved.append(own)
    try:
        configured = json.loads(os.environ.get('TRACEAI_TESTER_TARGET_TOKENS') or '{}')
        if isinstance(configured, dict):
            approved.extend(key for key, value in configured.items() if isinstance(value, dict))
    except (ValueError, TypeError):
        pass
    try:
        extra = json.loads(os.environ.get('TRACEAI_TESTER_ALLOWED_TARGETS') or '[]')
        if isinstance(extra, list):
            approved.extend(extra)
    except (ValueError, TypeError):
        pass
    return any(isinstance(url, str) and valid_target(url) and origin(url) == origin(target_url)
               for url in approved)


def target_tokens(app, target_url):
    """Credentials are only ever sent to an origin they were configured for."""
    try:
        configured = json.loads(os.environ.get('TRACEAI_TESTER_TARGET_TOKENS') or '{}')
        configured = {origin(key): value for key, value in configured.items() if isinstance(value, dict)}
    except (ValueError, AttributeError):
        configured = {}
    if origin(target_url) in configured:
        return configured[origin(target_url)]
    own = os.environ.get('TRACEAI_PUBLIC_URL') or os.environ.get('RENDER_EXTERNAL_URL')
    settings = app.state.settings
    if own and origin(own) == origin(target_url):
        return {name: secret.get_secret_value() for name, secret in
                (('api', settings.api_token), ('reset', settings.reset_token)) if secret}
    return {}


def client(app, timeout):
    return httpx.Client(timeout=timeout, follow_redirects=False, transport=app.state.tester_transport)


def forwarded_error(response):
    try:
        body = response.json()
    except ValueError:
        body = {}
    body = body if isinstance(body, dict) else {}
    if isinstance(body.get('message'), str) and body['message'].strip() and body.get('source') in SOURCES:
        # The course requires exact propagation of a conforming system problem.
        return problem(response.status_code, body['message'], body['source'])
    return problem(500, 'Target system setup returned a malformed error response.', 'system')


def prepare_target(app, target_url):
    target_origin = origin(target_url)
    with app.state.tester_lock:
        now = session_clock()
        prune_tester_sessions(app.state, now)
        if (target_origin in app.state.tester_preparing or any(
                origin(session['target_url']) == target_origin and session['status'] in ('ready', 'running')
                for session in app.state.tester_sessions.values())):
            return problem(409, 'Another suite already reserves this target; run it or retrieve its completed report first.', 'tester')
        active = len(app.state.tester_preparing) + sum(
            item['status'] in ('ready', 'running') for item in app.state.tester_sessions.values())
        if active >= app.state.settings.tester_concurrent_limit:
            return problem(409, 'Tester admission limit reached; retry after active suites finish.', 'tester')
        attempts = app.state.tester_setup_attempts
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) >= app.state.settings.tester_setup_limit_per_minute:
            return problem(409, 'Tester setup rate limit reached; retry later.', 'tester')
        prune_tester_sessions(app.state, now, make_room=True)
        if len(app.state.tester_sessions) + len(app.state.tester_preparing) >= app.state.settings.test_session_limit:
            return problem(409, 'Tester session capacity reached; retry later.', 'tester')
        attempts.append(now)
        app.state.tester_preparing.add(target_origin)
    try:
        return prepare_reserved_target(app, target_url)
    finally:
        with app.state.tester_lock:
            app.state.tester_preparing.discard(target_origin)


def prepare_reserved_target(app, target_url):
    session_id = str(uuid4())
    tokens = target_tokens(app, target_url)
    headers = {'Authorization': 'Bearer ' + tokens['reset']} if tokens.get('reset') else {}
    try:
        with client(app, SETUP_TIMEOUT) as http:
            response = http.post(target_url + '/test/setup', json={'session_id': session_id, 'setup': {}}, headers=headers)
    except httpx.HTTPError as exc:
        return problem(500, f'Could not reach the target system setup ({type(exc).__name__}).', 'communication')
    if response.status_code not in (200, 201):
        return forwarded_error(response)
    try:
        confirmed = response.json().get('session_id')
    except (ValueError, AttributeError):
        confirmed = None
    if confirmed != session_id:
        return problem(500, 'Target system setup did not return the supplied session ID.', 'system')
    with app.state.tester_lock:
        app.state.tester_sessions[session_id] = {
            'target_url': target_url, 'status': 'ready', 'report': None,
            'expires_at': session_clock() + app.state.settings.test_session_ttl_seconds}
    return JSONResponse(status_code=201, content={'session_id': session_id})


@tester_router.post('/test/setup', include_in_schema=False)
async def tester_setup(request: Request):
    body = await json_object(request)
    target = body.get('target_url') if body else None
    if not isinstance(target, str) or not valid_target(target):
        return problem(400, 'Body must be {"target_url": "<http(s) base URL without query, fragment or credentials>"}.', 'tester')
    if not allowed_target(target):
        return problem(403, 'Target origin is not approved by the tester operator.', 'tester')
    return await run_in_threadpool(prepare_target, request.app, target.rstrip('/'))


def invalid_token(tokens):
    value = 'invalid-synthetic-token'
    while value in tokens.values():
        value += '-invalid'
    return value


def evaluate(runner, http, target_url, tokens, check, contract):
    headers = {}
    if check['auth'] == 'invalid':
        headers['Authorization'] = 'Bearer ' + invalid_token(tokens)
    elif check['auth'] in ('api', 'reset') and tokens.get(check['auth']):
        headers['Authorization'] = 'Bearer ' + tokens[check['auth']]
    kwargs = {'headers': headers}
    if 'body' in check:
        kwargs['json'] = check['body']
    if 'rawBody' in check or 'rawBytes' in check:
        kwargs['content'] = check.get('rawBytes', check.get('rawBody'))
        headers['Content-Type'] = 'application/json'
    call = f"{check['method']} {check['path']}"
    expected = check['expectedStatus']
    try:
        response = http.request(check['method'], target_url + check['path'], **kwargs)
    except httpx.TimeoutException:
        return {'outcome': 'error', 'source': 'communication',
                'message': f'The {call} request timed out. No response was available to evaluate.'}
    except httpx.HTTPError as exc:
        return {'outcome': 'error', 'source': 'communication',
                'message': f'The {call} request failed ({type(exc).__name__}). No response was available to evaluate.'}
    if response.status_code >= 500 and expected < 500:
        return {'outcome': 'error', 'source': 'system',
                'message': f'{call}: expected HTTP {expected}; the target reported an internal failure (HTTP {response.status_code}).'}
    try:
        runner.check_response(response, check, contract)
    except runner.CheckFailure as exc:
        return {'outcome': 'fail', 'message': f'{call}: {exc}'}
    detail = ' and the expected body' if 'expectedBody' in check else ' with a contract-conforming body'
    return {'outcome': 'pass', 'message': f'{call}: expected HTTP {expected}; received HTTP {expected}{detail}.'}


def code_coverage(http, target_url, session_id):
    try:
        response = http.get(target_url + '/test/report', params={'session_id': session_id})
        body = response.json() if response.status_code == 200 else None
        code = (body['coverage']['code'] if isinstance(body, dict)
                and body.get('session_id') == session_id else None)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        code = None
    if isinstance(code, dict) and isinstance(code.get('basis'), str) and code['basis'].strip():
        covered, total = code.get('covered'), code.get('total')
        unknown = covered is None and total is None
        measured = (all(isinstance(value,int) and not isinstance(value,bool) and value>=0
                        for value in (covered,total)) and covered<=total)
        if unknown or measured:
            return {'covered':covered,'total':total,'basis':code['basis']}
    return {'covered': None, 'total': None, 'basis': 'Source lines; the target system report was unavailable or malformed'}


DESIGN = json.loads(files('traceai').joinpath('design-requirements.json').read_text())
MODEL_REQUIREMENTS = DESIGN['requirements']
MODEL_BASIS = (f"Design requirements {DESIGN['version']}; all mapped project checks must be executed; "
               f"only evaluated pass/fail responses count, not errors/skips. Mapping: {DESIGN['mapping_url']}")


def model_coverage(executed_checks):
    executed = {check['name'] for check in executed_checks}
    covered = sum(bool(item['checks']) and set(item['checks']).issubset(executed)
                  for item in MODEL_REQUIREMENTS)
    return {'covered': covered, 'total': len(MODEL_REQUIREMENTS), 'basis': MODEL_BASIS}


def coverage(status_tool, data, checks, results, code, same_team=False):
    executed = {row['test_id'] for row in results if row['outcome'] != 'skip'}
    operations = [op for op in data['operations']
                  if any(check['name'] in executed and check['method'] == op['method']
                         and status_tool.operation_path(check['path']) == op['path'] for check in checks)]
    criteria = [ac for ac, criterion in data['acceptanceCriteria'].items()
                if any(name in executed for name in status_tool.criterion_checks(criterion, checks))]
    measured = {'code': code,
            'component': {'covered': len(operations), 'total': len(data['operations']),
                          'basis': "Operations of the pod's common interface (Phase 2 Section 5.1) exercised by at least one executed test"},
            'system': {'covered': len(criteria), 'total': len(data['acceptanceCriteria']),
                       'basis': 'Acceptance criteria AC-01 to AC-11 (Phase 2 Section 4.1) exercised by at least one executed test'}}
    if same_team:
        evaluated = {row['test_id'] for row in results if row['outcome'] in ('pass', 'fail')}
        measured['model'] = model_coverage([check for check in checks if check['name'] in evaluated])
    return measured


def suite_plan():
    runner = load_tool('run_phase3_api_tests')
    enabled = lambda name: os.environ.get(name,'false').lower() in ('true','1')
    timeline = enabled('TRACEAI_TEST_TIMELINE_ENABLED')
    records = enabled('TRACEAI_TEST_RECORDS_ENABLED')
    reports = enabled('TRACEAI_TEST_REPORTS_ENABLED')
    profile = 'phase4-reports' if reports else 'phase4-records' if records else 'phase4-timeline' if timeline else 'phase3'
    return runner, runner.planned_checks(runner.ROOT,include_timeline=timeline,include_records=records,include_reports=reports)+[CLEANUP], profile


@tester_router.get('', include_in_schema=False)
@tester_router.get('/', include_in_schema=False)
def tester_info():
    _, checks, profile = suite_plan()
    return {'service':'TraceAI hosted tester','profile':profile,'planned_checks':len(checks),
            'message':'Use the POST setup/run endpoints and GET report endpoint; this base URL describes the tester.',
            'resets_target_data':True,'check_budget_seconds':RUN_TIMEOUT,
            'documentation':'https://github.com/RamaniS123/TraceAI/blob/main/docs/testing-interface.md'}


def execute(app, session_id, session):
    target_url = session['target_url']
    same_team = own_system(target_url)
    report = {'session_id': session_id, 'target_url': target_url, 'results': [],
              'coverage': {name: {'covered': None, 'total': None, 'basis': 'Not measured because the tester aborted'}
                           for name in (('code', 'component', 'system', 'model') if same_team else
                                        ('code', 'component', 'system'))}}
    checks = []
    try:
        runner, checks, _ = suite_plan()
        status_tool = load_tool('phase_status')
        contract = json.loads(files('traceai').joinpath('openapi.json').read_text())
        data = json.loads((runner.ROOT / 'docs/requirements.json').read_text(encoding='utf-8'))
        tokens = target_tokens(app, target_url)
        deadline = monotonic() + RUN_TIMEOUT
        with client(app, CHECK_TIMEOUT) as http:
            for check in checks:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("Tester check budget exhausted")
                http.timeout = httpx.Timeout(min(CHECK_TIMEOUT,remaining))
                report['results'].append({'test_id': check['name'],
                                          **evaluate(runner, http, target_url, tokens, check, contract)})
            code = code_coverage(http, target_url, session_id)
        report['coverage'] = coverage(status_tool, data, checks, report['results'], code, same_team)
    except Exception as exc:  # Keep recorded outcomes and account for every planned test.
        # Best-effort final coverage retrieval also permits an orderly handoff
        # after an abort. It never repeats a project call or a test run.
        try:
            with client(app, CHECK_TIMEOUT) as http:
                report['coverage']['code'] = code_coverage(http, target_url, session_id)
        except Exception:
            report['coverage']['code'] = {'covered': None, 'total': None,
                                         'basis': 'Source lines; coverage recovery after abort was unavailable'}
        done = {row['test_id'] for row in report['results']}
        remaining = [check['name'] for check in checks if check['name'] not in done]
        if remaining:
            report['results'].append({'test_id': remaining[0], 'outcome': 'error', 'source': 'tester',
                                      'message': f'The tester aborted before evaluating this test ({type(exc).__name__}).'})
            report['results'] += [{'test_id': name, 'outcome': 'skip', 'message': 'Not executed because the tester aborted.'}
                                  for name in remaining[1:]]
        elif not checks:
            report['results'].append({'test_id': 'tester-start', 'outcome': 'error', 'source': 'tester',
                                      'message': f'The tester could not load its test plan ({type(exc).__name__}).'})
        complete_tester_session(app.state, session, 'aborted', report)
        return problem(500, 'The tester aborted; retrieve the stored report with /test/report.', 'tester')
    complete_tester_session(app.state, session, 'done', report)
    return JSONResponse(status_code=200, content=report)


@tester_router.post('/test/run', include_in_schema=False)
async def tester_run(request: Request):
    body = await json_object(request)
    session_id = body.get('session_id') if body else None
    if not isinstance(session_id, str) or not session_id:
        return problem(400, 'Body must be {"session_id": "<id from /test/setup>"}.', 'tester')
    with request.app.state.tester_lock:
        prune_tester_sessions(request.app.state, session_clock())
        session = request.app.state.tester_sessions.get(session_id)
        if session is None:
            return problem(404, 'Unknown tester session.', 'tester')
        if session['status'] != 'ready':
            return problem(409, 'This session has already run; create a new session to repeat the suite.', 'tester')
        session['status'] = 'running'
    return await run_in_threadpool(execute, request.app, session_id, session)


@tester_router.get('/test/report', include_in_schema=False)
def tester_report(request: Request):
    session_id = request.query_params.get('session_id')
    if not session_id:
        return problem(400, 'The session_id query parameter is required.', 'tester')
    with request.app.state.tester_lock:
        prune_tester_sessions(request.app.state, session_clock())
        session = request.app.state.tester_sessions.get(session_id)
        if session is None:
            return problem(404, 'Unknown tester session.', 'tester')
        if session['report'] is None:
            return problem(409, 'The suite has not ended; retry the lookup later.', 'tester')
        return JSONResponse(status_code=200, content=session['report'])
