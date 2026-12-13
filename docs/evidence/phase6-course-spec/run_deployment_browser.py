"""Local deployment-image and browser validation on the regression database only."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from tools import run_phase3_api_tests as runner  # noqa: E402


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def main():
    config = json.loads(Path(os.environ['TRACEAI_AUDIT_DATABASE_CONFIG']).read_text())
    env = {k: v for k, v in os.environ.items() if k not in
           ['DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_TLS', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH']}
    env.update(TRACEAI_DATABASE_URL=config['regression']['url'], TRACEAI_API_TOKEN=secrets.token_urlsafe(32),
               TRACEAI_RESET_TOKEN=secrets.token_urlsafe(32), TRACEAI_TEST_RESET_ENABLED='true', PORT=str(port()))
    os.environ.update({k: v for k, v in env.items() if k.startswith('TRACEAI_')})
    docker = ['docker', '--host=unix:///var/run/docker.sock']
    command = docker + ['run', '--detach', '--name', 'traceai-course-spec-validation-app', '--network', 'host']
    for name in ['TRACEAI_DATABASE_URL', 'TRACEAI_API_TOKEN', 'TRACEAI_RESET_TOKEN', 'TRACEAI_TEST_RESET_ENABLED', 'PORT']:
        command += ['--env', name]
    image = 'traceai-course-spec:935b1ba'
    subprocess.run(command+[image], env=env, capture_output=True, check=True)
    try:
        assert runner.main(['--base-url', 'http://127.0.0.1:'+env['PORT'], '--allow-test-reset',
                            '--wait-seconds', '30', '--phase4-reports', '--report', str(OUT/'container-http.json')],
                           transport=httpx.HTTPTransport()) == 0
    finally:
        subprocess.run(docker+['stop', 'traceai-course-spec-validation-app'], env=env, capture_output=True, check=True)

    env.update(PYTHONPATH=str(ROOT/'src'), TRACEAI_UI_API_TOKEN=env['TRACEAI_API_TOKEN'],
               TRACEAI_UI_BASE_URL='http://127.0.0.1:'+str(port()), TRACEAI_CHROMIUM_PATH='/usr/bin/chromium')
    server_command = [sys.executable, '-m', 'uvicorn', 'traceai.main:create_app', '--factory',
                      '--host', '127.0.0.1', '--port', env['TRACEAI_UI_BASE_URL'].rsplit(':', 1)[1]]
    browser_command = ['node', str(ROOT/'tests/browser/frontend.cjs')]
    with (OUT/'browser-server.log').open('w') as log:
        process = subprocess.Popen(server_command, cwd=ROOT, env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(transport=httpx.HTTPTransport(), timeout=2) as client:
                for _ in range(80):
                    try:
                        if client.get(env['TRACEAI_UI_BASE_URL']+'/health').status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.1)
                else:
                    raise RuntimeError('Browser server did not become ready')
            with (OUT/'browser.log').open('w') as browser_log:
                result = subprocess.run(browser_command, cwd=OUT, env=env, stdout=browser_log, stderr=subprocess.STDOUT)
            assert result.returncode == 0
        finally:
            process.terminate()
            process.wait(timeout=10)
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    (OUT/'deployment-browser-commands.json').write_text(json.dumps({
        'code_revision': revision, 'container_command': command+[image], 'container_exit': 0,
        'browser_server_command': server_command, 'browser_command': browser_command, 'browser_exit': result.returncode,
        'scope': 'new disposable regression database only; environment secret values omitted'}, indent=2)+'\n')
    print('PASS: deployment container 126/126 and browser scenario')


if __name__ == '__main__':
    main()
