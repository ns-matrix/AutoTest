import os,threading,time,json
import pytest,uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
import app,flow_graph

def test_guard(monkeypatch):
    monkeypatch.setenv('AUTOTEST_OFFLINE','1')
    c=TestClient(app.app,base_url='http://127.0.0.1')
    h={'origin':'http://127.0.0.1','x-autotest':'reviewed'}
    x={'method':'DELETE','url':'https://example.invalid/'}
    assert c.post('/client/send',json=x).status_code==403
    assert c.post('/client/send',headers=h,json=x).status_code==400
    x['method']='GET'
    assert 'outside' in c.post('/client/send',headers=h,json=x).text

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='browser required')
def test_workbench(tmp_path,monkeypatch):
    from fastapi.responses import HTMLResponse
    @app.app.get('/fixture-page',response_class=HTMLResponse)
    def fixture():
        return "<script>fetch('/history?q=tokenvalue')</script>"
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    mount=next(r for r in app.app.routes if r.path=='/reports')
    monkeypatch.setattr(mount.app,'all_directories',[str(tmp_path)])
    server=uvicorn.Server(uvicorn.Config(app.app,host='127.0.0.1',port=3895,log_level='error'))
    threading.Thread(target=server.run,daemon=True).start()
    try:
        for _ in range(80):
            if server.started:break
            time.sleep(.1)
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            p=b.new_page();p.set_default_timeout(4000)
            base='http://127.0.0.1:3895'
            p.goto(base+'/client')
            p.fill('#url',base+'/history?token=neverSaveMe')
            p.fill('#headers','{"X-Token":"neverSaveMe"}')
            p.click('#save')
            p.click('#send')
            p.wait_for_function("document.querySelector('#status').textContent.startsWith('HTTP 200')")
            assert 'neverSaveMe' not in p.evaluate('JSON.stringify(localStorage)')
            p.click('#reset');p.locator('#favs button').first.click()
            assert p.input_value('#url').endswith('token=')
            p.locator('#capture summary').click()
            p.fill('#site',base+'/fixture-page')
            p.fill('#exe',os.environ['AUTOTEST_BROWSER'])
            p.fill('#seconds','1')
            p.click('#startCapture')
            p.locator('#traffic button').first.wait_for(timeout=20000)
            assert 'tokenvalue' not in p.inner_text('#traffic')
            assert p.locator('#analytics').is_visible()
            p.locator('#traffic button').first.click()
            assert p.input_value('#url').startswith(base+'/history?q=%7B%7B') and 'tokenvalue' not in p.input_value('#url')
            p.click('#send')
            assert 'placeholders' in p.inner_text('#status')
            p.set_content("""<app-root ng-version="19"><user-card id="card"></user-card></app-root>
            <script>class Card{constructor(){this.price=22;this.password='hidden'}}
            window.ng={getComponent:e=>e.id==='card'?new Card():null,getListeners:()=>[{name:'click'}]}</script>""")
            rows=p.evaluate(flow_graph.TREE,[])
            graph=flow_graph.build(rows,[],[])
            assert 'password' not in json.dumps(graph)
            p.set_content(flow_graph.html(graph))
            p.get_by_text('Angular & performance').click()
            p.locator('#tree').get_by_text('Card',exact=True).click()
            assert 'price' in p.inner_text('#detail') and '#card' in p.inner_text('#detail')
            b.close()
    finally:server.should_exit=True
