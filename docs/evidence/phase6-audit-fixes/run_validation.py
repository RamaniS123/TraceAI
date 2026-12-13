"""Reproduce isolated audit validation; database config contains private local URLs.

Run with the locked development environment, never with hosted database URLs.
The private database JSON is outside the repository and is not an evidence file.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database-config', type=Path, required=True)
    parser.add_argument('--phase', choices=['regression', 'capacity', 'benchmark', 'benchmark-active'], required=True)
    parser.add_argument('--run-label', help='Distinct evidence name; never overwrites an earlier attempt')
    args = parser.parse_args()
    label = args.run_label or args.phase
    if not label.replace('-', '').isalnum():
        raise SystemExit('Run label must contain only letters, numbers and hyphens')
    config = json.loads(args.database_config.read_text())
    role = 'regression' if args.phase == 'regression' else 'benchmark'
    url = config[role]['url']
    from sqlalchemy.engine import make_url
    parsed = make_url(url)
    if parsed.host != '127.0.0.1' or not parsed.database.endswith('_test'):
        raise SystemExit('Requires an explicitly isolated loopback *_test database')
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    environment = {**os.environ, 'PYTHONPATH': str(ROOT/'src') + os.pathsep + str(ROOT),
                   'TRACEAI_DATABASE_URL': url, 'TRACEAI_TEST_DATABASE_URL': url}
    if args.phase != 'regression':
        environment['PYTHONPATH'] = str(OUT/'runtime') + os.pathsep + environment['PYTHONPATH']
        environment['TRACEAI_TEST_RESET_ENABLED'] = 'false'
    if args.phase == 'benchmark-active':
        environment['TRACEAI_AUDIT_ACTIVE_MONITORING'] = 'true'
        environment['TRACEAI_AUDIT_COUNTER_REPORT'] = str(OUT/(label+'-counter.json'))
    python = sys.executable
    commands = []
    if args.phase in ('regression', 'capacity'):
        commands += [[python, '-m', 'alembic', 'upgrade', 'head']]
    if args.phase == 'regression':
        commands += [[python, '-m', 'alembic', 'upgrade', 'head'], [python, '-m', 'alembic', 'check'],
                     [python, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '--junitxml='+str(OUT/'pytest.xml')],
                     [python, 'tools/check_local_reliability.py', '--allow-test-reset', '--report', str(OUT/'reliability.json')]]
    elif args.phase == 'capacity':
        commands += [[python, 'tools/check_phase5_capacity.py', '--allow-isolated-load',
                      '--manifest', str(OUT/'capacity-manifest.json'), '--report', str(OUT/'capacity.json')]]
    else:
        commands += [[python, 'tools/phase5_benchmark.py', '--allow-isolated-benchmark',
                      '--manifest', str(OUT/'capacity-manifest.json'), '--report', str(OUT/(label+'.json'))]]
    records = []
    for index, command in enumerate(commands):
        log = OUT / f'{label}-{index}.log'
        started = datetime.now(timezone.utc).isoformat()
        with log.open('w') as output:
            result = subprocess.run(command, cwd=ROOT, env=environment, stdout=output, stderr=subprocess.STDOUT)
        records.append({'argv': command, 'cwd': str(ROOT), 'exit_code': result.returncode,
                        'started_at': started, 'finished_at': datetime.now(timezone.utc).isoformat(),
                        'log': log.name, 'log_sha256': hashlib.sha256(log.read_bytes()).hexdigest()})
        print(args.phase, index, 'exit', result.returncode, 'log', log.name, flush=True)
        if result.returncode:
            break
    evidence = {'code_revision': revision, 'phase': args.phase, 'database_role': role,
                'database_name': parsed.database, 'commands': records,
                'environment_overrides': {'PYTHONPATH': environment['PYTHONPATH'],
                    'database_variables': 'matching private URL for the named isolated database; value omitted',
                    'active_monitoring': args.phase == 'benchmark-active'},
                'public_or_peer_requests': False}
    (OUT/(label+'-commands.json')).write_text(json.dumps(evidence, indent=2)+'\n')
    return records[-1]['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())
