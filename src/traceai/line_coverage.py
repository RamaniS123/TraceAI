"""Process-wide line coverage of the traceai package for course /test sessions.

Uses Python 3.12 ``sys.monitoring``, which observes every thread (including the
request thread pool). Each source line reports once and is then disabled, so the
steady-state cost is negligible. Measurement starts at system ``/test/setup`` and
is read by system ``/test/report``; it is not enabled otherwise.

Module-level lines of imported modules ran at import time, before any session,
and are counted as executed. ``testing_interface.py`` is excluded because it is
the test harness, not the system under test.
"""
import os
import sys
import threading
import types
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
EXCLUDED = frozenset({'testing_interface.py', 'line_coverage.py'})
BASIS = ('Executable Python source lines of the traceai service package (excluding the test '
         'harness), executed since the latest /test/setup; process-wide via sys.monitoring')

_lock = threading.Lock()
_hits = set()
_known = {}  # co_filename -> normalized package path, or None when outside the package
_tool_id = None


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


def start():
    """Begin (or restart) measurement; returns False when monitoring is unavailable."""
    global _tool_id
    with _lock:
        if _tool_id is None:
            _tool_id = _claim_tool_id()
            if _tool_id is None:
                return False
        _hits.clear()
        sys.monitoring.set_events(_tool_id, sys.monitoring.events.LINE)
        sys.monitoring.restart_events()  # Re-enable lines disabled during an earlier session.
        return True


def measure():
    """Return {'covered', 'total'} line counts, or None when measurement never started."""
    with _lock:
        if _tool_id is None:
            return None
        hits = set(_hits)
    loaded = {_norm(module.__file__) for module in list(sys.modules.values())
              if getattr(module, '__file__', None)}
    covered = total = 0
    for norm, path in _FILES.items():
        module = compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        executable = _lines(module)
        executed = {line for file, line in hits if file == norm}
        if norm in loaded:
            executed |= _lines(module, nested=False)
        total += len(executable)
        covered += len(executed & executable)
    return {'covered': covered, 'total': total}
