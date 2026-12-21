"""Run the local acceptance suite. Never run user collections or target an external system."""
import json,os,shutil,subprocess,sys,tempfile,threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from examples.mock import Demo
from apiscout.core import build

ROOT=Path(__file__).resolve().parent

def collection_check(binary):
    with tempfile.TemporaryDirectory() as temp:
        out=Path(temp)
        site=ThreadingHTTPServer(('127.0.0.1',0),Demo)
        threading.Thread(target=site.serve_forever,daemon=True).start()
        try:
            url='http://127.0.0.1:'+str(site.server_port)
            build(out,[dict(url=url+path,method='GET',source='spec') for path in ('/ok','/slow','/auth','/broken')])
            result=subprocess.run([binary,'run','postman/collection.json','-e','postman/environment.json',
                '--reporters','json','--reporter-json-export','newman.json'],cwd=out,timeout=40,
                env={**os.environ,'NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost'})
            run=json.loads((out/'newman.json').read_text(encoding='utf8'))['run']
            failures=sorted((x['source']['name'],x['error'].get('test')) for x in run['failures'])
            codes=[x['response']['code'] for x in run['executions']]
            expected=[('GET /auth','HTTP success'),('GET /broken','HTTP success'),('GET /slow','Latency')]
            if result.returncode!=1 or codes!=[200,200,401,500] or failures!=expected:
                raise RuntimeError(f'Unexpected Newman outcome {codes} {failures}')
            print('Newman verified expected controls',codes,failures)
        finally:
            site.shutdown()
            site.server_close()

def main():
    os.chdir(ROOT)
    os.environ.update(AUTOTEST_OFFLINE='1',AUTOTEST_HOSTS='')
    if not os.getenv('AUTOTEST_BROWSER'):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            os.environ['AUTOTEST_BROWSER']=pw.chromium.executable_path
    if not Path(os.environ['AUTOTEST_BROWSER']).is_file():
        raise SystemExit('Set AUTOTEST_BROWSER to the installed Chromium executable.')
    with tempfile.TemporaryDirectory() as temp:
        report=Path(temp)/'tests.xml'
        subprocess.run([sys.executable,'-m','pytest','-q','--junitxml',str(report),*sorted(p.name for p in ROOT.glob('test_*.py'))],check=True)
        from xml.etree import ElementTree
        if ElementTree.parse(report).findall('.//skipped'):
            raise SystemExit('Incomplete verification. At least one test was skipped.')
    subprocess.run([sys.executable,'test_selector_browser.py'],check=True)
    newman=shutil.which('newman')
    if not newman:raise SystemExit('Newman missing. Collection execution remains unverified.')
    collection_check(newman)
    print('Local suite complete. Target environment sign-off is separate.')

if __name__=='__main__':main()
