import json,os,shutil,subprocess,threading
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from types import SimpleNamespace
from urllib.parse import urlsplit,parse_qsl
import pytest
from apiscout.templates import capture
from apiscout.core import studio
from api_audit import Audit

def test_mask_body(tmp_path):
    req=SimpleNamespace(url='https://demo.test/orders?page=2&access_token=neverSave',method='POST',
        headers={'content-type':'application/json','authorization':'Bearer neverSave','cookie':'id=neverSave'},
        post_data_buffer=b'{"symbol":"ABC","page":2,"email":"neverSave","nested":{"address":"neverSave"}}')
    t=capture(req,'API-0001')
    assert 'neverSave' not in json.dumps(t)
    assert t['body']['page']==2 and t['body']['symbol']=='ABC' and t['session']
    req.headers={'content-type':'application/x-www-form-urlencoded'}
    req.post_data_buffer=b'page=1&symbol=ABC&password=neverSave'
    form=capture(req,'API-0002')
    assert form['kind']=='urlencoded' and 'neverSave' not in json.dumps(form)

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Chromium required')
def test_body_roundtrip(tmp_path):
    from playwright.sync_api import sync_playwright
    received=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type','text/html')
            self.end_headers()
            self.wfile.write(b'<h1>Search fixture</h1>')
        def do_POST(self):
            received.append((parse_qsl(urlsplit(self.path).query),json.loads(self.rfile.read(int(self.headers['content-length'])))))
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
    site=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=site.serve_forever,daemon=True).start()
    try:
        url='http://127.0.0.1:'+str(site.server_port)
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            p=b.new_page()
            run={}
            rows=[]
            audit=Audit(p.context,run,rows,lambda url:url.split('?')[0])
            p.context.on('response',audit.response)
            p.goto(url)
            for n in [1,2]:
                run['case_id']='TC-00'+str(n)
                p.evaluate("""n=>fetch('/quotes?page='+n,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({symbol:'ABC',limit:n})}).then(r=>r.json())""",n)
            studio(tmp_path,rows)
            scout=tmp_path/'scout'
            p.goto((scout/'report.html').as_uri()+'?case=TC-002')
            with p.expect_download(timeout=4000) as download:p.click('#saveSet',timeout=4000)
            items=json.loads(download.value.path().read_text())['item']
            assert len(items)==1 and 'page=2' in items[0]['request']['url']
            assert json.loads(items[0]['request']['body']['raw'])=={'symbol':'ABC','limit':2}
            b.close()
        assert len(received)==2
        if shutil.which('newman'):
            subprocess.run([shutil.which('newman'),'run','collection.json','-e','environment.json'],cwd=scout/'postman',check=True,timeout=30,env={**os.environ,'NO_PROXY':'127.0.0.1','no_proxy':'127.0.0.1'})
            assert len(received)==4 and sorted(received[:2])==sorted(received[2:])
    finally:
        site.shutdown()
        site.server_close()

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Chromium required')
def test_developer_review(tmp_path,monkeypatch):
    import app,uvicorn,time
    from playwright.sync_api import sync_playwright
    rid='abcdef012345'
    d=tmp_path/rid
    d.mkdir()
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    mount=next(r for r in app.app.routes if r.path=='/reports')
    monkeypatch.setattr(mount.app,'all_directories',[str(tmp_path)])
    run=dict(status='completed',url='https://demo.test',case_id='TC-003',cases=[])
    (d/'result.json').write_text(json.dumps(run))
    req=SimpleNamespace(url='https://demo.test/orders?page=2',method='POST',
        headers={'content-type':'application/json','authorization':'Bearer neverSave'},
        post_data_buffer=b'{"symbol":"ABC","limit":3,"email":"neverSave"}')
    rows=[]
    audit=Audit(SimpleNamespace(on=lambda *a:None),run,rows,lambda u:u.split('?')[0])
    class Request:
        url=req.url
        method=req.method
        resource_type='fetch'
        headers=req.headers
        post_data_buffer=req.post_data_buffer
    r=Request()
    audit.start(r)
    audit.response(SimpleNamespace(request=r,status=500,headers={}))
    audit.finished(r)
    audit.save(d)
    studio(d,rows)
    for f in d.rglob('*'):
        if f.is_file() and f.suffix!='.zip':assert 'neverSave' not in f.read_text(encoding='utf8')
    server=uvicorn.Server(uvicorn.Config(app.app,host='127.0.0.1',port=3896,log_level='error'))
    threading.Thread(target=server.run,daemon=True).start()
    try:
        for _ in range(80):
            if server.started:break
            time.sleep(.1)
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            p=b.new_page()
            p.set_default_timeout(4000)
            p.goto('http://127.0.0.1:3896/dashboard?run='+rid+'&view=apis')
            p.get_by_text('Inspect request',exact=True).click()
            p.locator('#examples summary').click()
            assert 'Needs input' in p.inner_text('#examples')
            p.get_by_text('Edit & test',exact=True).click()
            from playwright.sync_api import expect
            import re
            frame=p.frame_locator('iframe[title="Request editor"]')
            expect(frame.locator('#body')).to_have_value(re.compile('ABC'))
            assert frame.locator('#method').input_value()=='POST' and 'page=2' in frame.locator('#url').input_value()
            assert 'application/json' in frame.locator('#headers').input_value()
            frame.locator('#send').click()
            expect(frame.locator('#status')).to_contain_text('placeholders')
            assert '/dashboard' in p.url
            b.close()
    finally:server.should_exit=True
