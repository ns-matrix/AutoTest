import asyncio,os,json
import pytest
from pathlib import Path
from playwright.async_api import async_playwright
import app

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Chromium required')
def test_header_api(tmp_path,monkeypatch):
    from fastapi.responses import HTMLResponse
    import threading,uvicorn,time
    from fastapi import FastAPI
    site=FastAPI()
    @site.get('/',response_class=HTMLResponse)
    def page():
        return """<div id="main_menu"><input id="mainGetQuoteSearchBar" placeholder="Search by Company" oninput="fetch('/quotes?symbol=private').then(r=>r.json()).then(x=>document.querySelector('output').textContent=x.value)">
        <button id="searchButton" onclick="fetch('/missing')">Search</button><output>Waiting</output><a href="/">Home</a></div><button id="outside">Search</button>"""
    @site.get('/quotes')
    def quotes():return {'value':'Matched'}
    server=uvicorn.Server(uvicorn.Config(site,host='127.0.0.1',port=3899,log_level='error'))
    threading.Thread(target=server.run,daemon=True).start()
    for _ in range(60):
        if server.started:break
        time.sleep(.1)
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    cfg=app.Run(url='http://127.0.0.1:3899/',mode='selector',selectors=['#main_menu'],automatic=True,allow_interactions=True,browser_path=os.environ['AUTOTEST_BROWSER'],base_url='')
    app.runs['demo']={'url':cfg.url,'status':'running','cases':[],'done':0,'reviewed':0,'mode':'selector'}
    try:asyncio.run(app.execute('demo',cfg))
    finally:server.should_exit=True
    run=app.runs.pop('demo')
    assert run['status']=='completed',run.get('error')
    assert [x['action'] for x in run['cases']]==['navigate','visible','fill','click','link']
    assert run['cases'][-1]['status']=='PASSED',run['cases'][-1]['reason']
    d=tmp_path/'demo'
    audit=json.loads((d/'api_checks.json').read_text())
    assert audit['summary']=={'PASS':1,'FAIL':1},audit
    assert audit['requests'][0]['case']=='TC-003' and 'clock_delta_s' in audit['requests'][0]
    export=(d/'postman_collection.json').read_text()
    assert 'private' not in export and 'symbol={{' in export and len(json.loads(export)['item'])==2
    assert (d/'api.html').exists()

def test_failed_and_pending(tmp_path):
    from api_audit import Audit
    class Context:
        def on(self,*args):pass
    class Req:
        resource_type='fetch'
        method='POST'
        url='https://user:pass@example.com/token/secret?key=private'
        failure='connection reset'
    rows=[]
    audit=Audit(Context(),{},rows,app.safe_url)
    req=Req()
    audit.start(req)
    audit.failed(req)
    audit.start(Req())
    audit.save(tmp_path)
    assert [x['result'] for x in rows]==['FAIL','INCOMPLETE']
    template=(tmp_path/'postman_collection.json').read_text()
    assert all(x not in template for x in ['secret','private','user:pass'])
    assert len(json.loads(template)['item'])==1
