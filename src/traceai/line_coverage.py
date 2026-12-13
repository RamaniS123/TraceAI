"""Process-wide line coverage of the traceai package for course /test sessions.

Uses Python 3.12 ``sys.monitoring``, which observes every thread (including the
request thread pool). Each source line reports once and is then disabled, so the
steady-state cost is negligible. Measurement starts at system ``/test/setup`` and
is read by system ``/test/report``; it is not enabled otherwise.

Only LINE events observed after the measurement starts receive credit. Imports
before setup receive no inferred credit. Reports only read the active measurement;
an admitted new setup freezes it under the previous session's key.
"""
import os
import sys
import threading
import types
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
EXCLUDED = frozenset({'testing_interface.py', 'line_coverage.py'})
BASIS = ('Executable Python source lines of the traceai service package (excluding the test '
         'harness and counter), observed since this session setup; report reads do not stop '
         'measurement; an admitted next setup seals the previous snapshot; pre-setup imports excluded')

_lock = threading.Lock()
_hits = set()
_known = {}  # co_filename -> normalized package path, or None when outside the package
_tool_id = None
_recording = False
_active_session = None
_snapshots = {}


def _norm(path):
    return os.path.normcase(os.path.realpath(path))


def _source_files():
    return {_norm(path): path for path in sorted(PACKAGE_DIR.glob('*.py')) if path.name not in EXCLUDED}


_FILES = _source_files()


def _lines(code, nested=True):
    found = {line for _, _, line in code.co_lines() if line}
    if nested:
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                found |= _lines(const)
    return found


def _on_line(code, line, known=_known, hits=_hits, files=_FILES, norm=_norm, disable=sys.monitoring.DISABLE):
    # Bound defaults keep the callback valid during interpreter shutdown, when module globals are cleared.
    name = code.co_filename
    path = known.get(name, False)
    if path is False:
        normalized = norm(name)
        path = known[name] = normalized if normalized in files else None
    if path is not None:
        hits.add((path, line))
    return disable


def _claim_tool_id():
    monitoring = sys.monitoring
    for tool_id in (monitoring.COVERAGE_ID, 4):
        try:
            monitoring.use_tool_id(tool_id, 'traceai-test-coverage')
        except ValueError:  # Already used, e.g. by a coverage tool running the test suite.
            continue
        monitoring.register_callback(tool_id, monitoring.events.LINE, _on_line)
        return tool_id
    return None


def _stop_locked():
    global _recording, _active_session
    if _recording:
        sys.monitoring.set_events(_tool_id, 0)
        if _active_session is not None:
            _snapshots[_active_session] = _counts()
    _recording = False
    _active_session = None


def stop():
    """Freeze the current session before the next setup resets shared data."""
    with _lock:
        _stop_locked()


def start(session_id=None):
    """Begin (or restart) measurement; returns False when monitoring is unavailable."""
    global _tool_id, _recording, _active_session
    with _lock:
        _stop_locked()
        if _tool_id is None:
            _tool_id = _claim_tool_id()
            if _tool_id is None:
                if session_id is not None:
                    _snapshots[session_id] = None
                return False
        _hits.clear()
        _active_session = session_id
        _recording = True
        sys.monitoring.set_events(_tool_id, sys.monitoring.events.LINE)
        sys.monitoring.restart_events()  # Re-enable lines disabled during an earlier session.
        return True


def _counts():
    hits = set(_hits)
    covered = total = 0
    for norm, path in _FILES.items():
        module = compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        executable = _lines(module)
        executed = {line for file, line in hits if file == norm}
        total += len(executable)
        covered += len(executed & executable)
    return {'covered': covered, 'total': total}


def measure():
    """Read the raw active counter, without inferring pre-setup execution."""
    with _lock:
        return _counts() if _tool_id is not None else None


def finish(session_id):
    """Freeze and return this session's counts; later sessions cannot replace them."""
    with _lock:
        if session_id == _active_session:
            _stop_locked()
        counts = _snapshots.get(session_id)
        return dict(counts) if counts is not None else None


def read(session_id):
    """Read coverage so far without stopping monitoring or changing saved counts."""
    with _lock:
        if session_id == _active_session and _recording:
            return _counts()
        counts = _snapshots.get(session_id)
        return dict(counts) if counts is not None else None


def forget(session_id):
    """Discard an expired/evicted session's snapshot without affecting another session."""
    with _lock:
        if session_id == _active_session:
            _stop_locked()
        _snapshots.pop(session_id, None)
