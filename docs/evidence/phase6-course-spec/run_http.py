import json, os, secrets, socket, subprocess, sys, time
from pathlib import Path
import httpx

root = Path(__file__).resolve().parents[3]
out = Path(__file__).resolve().parent
url = json.loads(Path(os.environ['TRACEAI_AUDIT_DATABASE_CONFIG']).read_text())['regression']['url']
sock = socket.socket(); sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]; sock.close()
base=f'http://127.0.0.1:{port}'
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip()
env={**os.environ,'PYTHONPATH':str(root/'src'),'TRACEAI_DATABASE_URL':url,
     'TRACEAI_API_TOKEN':secrets.token_urlsafe(32),'TRACEAI_RESET_TOKEN':secrets.token_urlsafe(32),
     'TRACEAI_TEST_RESET_ENABLED':'true','TRACEAI_TEST_REPORTS_ENABLED':'true',
     'TRACEAI_PUBLIC_URL':base,'PORT':str(port),'RENDER_GIT_COMMIT':revision}
os.environ.update({k:v for k,v in env.items() if k.startswith('TRACEAI_')})

def ready(process):
    with httpx.Client(transport=httpx.HTTPTransport(),timeout=2) as client:
        for _ in range(80):
            if process.poll() is not None: raise RuntimeError('Audit server exited')
            try:
                if client.get(base+'/health').status_code==200:return
            except httpx.HTTPError: pass
            time.sleep(.1)
    raise RuntimeError('Audit server readiness timeout')

with (out/'startup.log').open('w') as log:
    process=subprocess.Popen([sys.executable,'-m','traceai.startup'],cwd=root,env=env,stdout=log,stderr=log)
    try:
        ready(process)
        from tools import run_phase3_api_tests as runner
        for name,flag in [('foundation',[]),('timeline',['--phase4-timeline']),('records',['--phase4-records']),('reports',['--phase4-reports'])]:
            result=runner.main(['--base-url',base,'--allow-test-reset','--report',str(out/(name+'.json')),*flag],transport=httpx.HTTPTransport())
            if result:raise RuntimeError('HTTP profile failed: '+name)
        with httpx.Client(transport=httpx.HTTPTransport(),timeout=5) as client:
            for path in ['/','/health']:
                response=client.head(base+path);print('HEAD',path,response.status_code,'bytes',len(response.content))
            print('served contract matches',client.get(base+'/openapi.json').json()==json.loads((root/'contracts/openapi.json').read_text()))
        # Direct loopback transport for this owned local server; proxy environment remains intact.
        from tools import check_release_health as release
        opener=release.build_opener(release.NoRedirect(),__import__('urllib.request',fromlist=['ProxyHandler']).ProxyHandler({}))
        sample=release.probe(base,5,opener=opener)
        assert release.successful(sample,'0.4.2',revision)
        (out/'release-health.json').write_text(json.dumps(sample,indent=2))
        print('local release probe matched expected revision')
    finally:
        process.terminate();process.wait(timeout=10)

# Run the actual hosted tester implementation locally. The sole runtime override
# selects direct HTTP for this owned loopback target; no repository file changes.
launcher="import httpx,uvicorn; from traceai.main import create_app; app=create_app(); app.state.tester_transport=httpx.HTTPTransport(); uvicorn.run(app,host='127.0.0.1',port="+str(port)+")"
with (out/'tester.log').open('w') as log:
    process=subprocess.Popen([sys.executable,'-c',launcher],cwd=root,env=env,stdout=log,stderr=log)
    try:
        ready(process)
        from tools import check_testing_interface as checker
        evidence={'stages':[],'problems':[]}
        with httpx.Client(transport=httpx.HTTPTransport(),timeout=300) as client:
            status=checker.execute(client,base+'/tester',base,evidence,True,True)
            print('local tester exchange exit',status,'counts',evidence.get('counts'),'coverage',evidence.get('suite_report',{}).get('coverage'),'problems',evidence['problems'])
            assert status==0
            (out/'tester-exchange.json').write_text(json.dumps(evidence,indent=2))
            # Demonstrate old session reports are not frozen when another setup begins.
            sid=evidence['session_id']; before=client.get(base+'/test/report',params={'session_id':sid}).json()
            response=client.post(base+'/test/setup',headers={'Authorization':'Bearer '+env['TRACEAI_RESET_TOKEN']},json={'session_id':'audit-second-session','setup':{}})
            assert response.status_code==201
            after=client.get(base+'/test/report',params={'session_id':sid}).json()
            assert before == after, 'Earlier session coverage changed after a new setup'
            print('Earlier session snapshot preserved after a new setup')
            (out/'session-attribution.json').write_text(json.dumps({'before':before,'after':after},indent=2))
    finally:
        process.terminate();process.wait(timeout=10)
