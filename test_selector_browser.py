"""Run with python test_selector_browser.py and AUTOTEST_BROWSER set to a Chromium executable."""
import os, threading, tempfile, time
from pathlib import Path
import httpx, uvicorn
from playwright.sync_api import sync_playwright
from fastapi.responses import HTMLResponse
import app

@app.app.get('/sample',response_class=HTMLResponse)
def sample():
    return """<button id="go" aria-controls="next" onclick="document.querySelector('#next').disabled=false">Enable</button>
    <button disabled id="next">Next</button>
    <input id="search" type="search" onkeydown="if(event.key==='Enter') setTimeout(()=>document.querySelector('#result').textContent='Matched',300)">
    <output id="result">Waiting</output>
    <a href="/detail" id="link">Details</a><a href="/detail" target="_blank" id="tab">New tab</a>"""

@app.app.get('/detail',response_class=HTMLResponse)
def detail():
    return '<title>Product detail</title><h1>Product details</h1>'

def smoke():
    exe=os.environ['AUTOTEST_BROWSER']
    base='http://127.0.0.1:3857'
    server=uvicorn.Server(uvicorn.Config(app.app,host='127.0.0.1',port=3857,log_level='error'))
    threading.Thread(target=server.run,daemon=True).start()
    for _ in range(60):
        if server.started:break
        time.sleep(.1)
    client=httpx.Client(base_url=base,trust_env=False)
    cfg=dict(url=base+'/sample',browser_path=exe,allow_interactions=True,base_url='',mode='selector')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=exe)
        page=browser.new_page();page.set_default_timeout(5000)
        page.on('pageerror',lambda e:print('JS error',e))
        page.goto(base)
        page.locator('#u').fill(base+'/sample')
        page.locator('#p').fill(exe)
        page.get_by_text('Auto-detect elements',exact=True).click()
        frame=page.frame_locator('#flowFrame')
        frame.locator('#allCases').click(timeout=12000)
        assert frame.locator('article input:checked').count()>=5
        frame.locator('#clearCases').click()
        frame.locator('nav input').fill('#go')
        frame.locator('#matching').click()
        frame.locator('nav input').fill('')
        assert frame.locator('article input:checked').count()==1
        frame.locator('#applyCases').click()
        assert not page.locator('#pairForm').evaluate('e=>e.open')
        page.locator('#allow').check()
        page.locator('#multi').fill('#unrelated')
        with page.expect_response(lambda r:r.url==base+'/run') as reply:
            page.locator('#runBatch').click()
        picked=reply.value.json()['id']
        page.wait_for_function("document.querySelector('#msg').textContent.includes('completed')",timeout=20000)
        chosen=client.get('/status/'+picked).json()['cases']
        assert len(chosen)==2 and chosen[1]['selector']=='#go' and chosen[1]['status']=='PASSED',chosen[1]['reason']
        page.get_by_role('button',name='Test workspace').click()
        page.locator('#multi').fill('')
        page.locator('#groupMap summary').first.click(timeout=12000)
        page.get_by_text('aria-controls → #next',exact=True).click()
        assert page.locator('#sourceA').input_value()=='#go'
        assert page.locator('#outputB').input_value()=='#next'
        page.get_by_text('Queue group',exact=True).first.click()
        assert '#go' in page.locator('#multi').input_value()
        assert not page.locator('#a').is_checked()
        page.locator('#outputB').fill('#next')
        page.locator('#conditionB').select_option('enabled')
        page.get_by_text('Add test case',exact=True).click(timeout=4000)
        import json
        steps=json.loads(page.locator('#s').input_value())
        steps.extend([dict(action='search',selector='#search',value='sample',expected_selector='#result',expected_text='Matched',condition='changed'),
                      dict(action='link',selector='#link'),dict(action='link',selector='#tab'),dict(action='visible',selector='#go')])
        rid=client.post('/run',json={**cfg,'steps':steps}).json()['id']
        def wait(rid):
            for _ in range(220):
                r=client.get('/status/'+rid).json()
                if r['status']!='running':break
                time.sleep(.25)
            print(r['status'],r.get('error'),[(c['status'],c['reason'][:120]) for c in r['cases']])
            return r
        r=wait(rid)
        assert r['summary']['PASSED']==6
        assert r['cases'][1]['linked_outputs'][0]['changed']
        assert r['cases'][1]['linked_outputs'][0]['image']
        assert 'Observed change' in client.get('/reports/'+rid+'/index.html').text
        assert any(e['target']=='#next' and 'disabled' in e['fields'] for e in r['cases'][1]['dependencies'])
        assert all(c['destination']['title']=='Product detail' for c in r['cases'][3:5])
        page.goto(base+'/reports/'+rid+'/index.html')
        page.locator('#TC-002 a.download').click(timeout=4000)
        page.locator('#reviewPlan select').wait_for(timeout=4000)
        assert page.locator('#reviewPlan select').input_value()=='TC-002'
        page.get_by_role('button',name='Test workspace').click()
        page.get_by_text('Model and evidence settings').click()
        page.locator('#p').fill(exe)
        page.locator('#b').fill('')
        page.locator('#allow').check()
        page.get_by_role('button',name='Reports & replay').click()
        page.locator('#reviewPlan button').click()
        page.wait_for_function("document.querySelector('#msg').textContent.includes('completed')",timeout=16000)
        assert page.locator('#caseList button').count()==2
        print('Report replay completed for TC-002')
        auto=client.post('/run',json={**cfg,'automatic':True,'selectors':['#link']}).json()['id']
        result=wait(auto)
        assert result['cases'][-1]['action']=='link' and result['summary']['PASSED']==3
        page.goto(base+'/logs')
        page.locator('#entries article').first.wait_for(timeout=5000)
        page.locator('#pause').click()
        assert page.locator('#pause').inner_text()=='Resume'
        url=base+'/reports/'+rid+'/graph.'
        assert client.get(url+'json').json()['summary']['observed']>0
        page.goto(url+'html')
        assert page.locator('#tree button').count()>0
        page.get_by_text('Relationships',exact=True).click()
        assert page.locator('svg').count()
        page.get_by_text('Test plan',exact=True).click()
        assert page.locator('ol').count()
        page.get_by_text('Case evidence',exact=True).click()
        page.wait_for_function("Array.from(document.images).some(i=>i.naturalWidth>0)",timeout=5000)
        page.get_by_text('Test plan',exact=True).click()
        page.locator('#allCases').click()
        page.locator('#applyCases').click()
        page.locator('#batch').wait_for()
        assert page.locator('#batchList p').count()==5
        assert not page.locator('#allow').is_checked()
        page.get_by_text('Model and evidence settings').click()
        page.locator('#p').fill(exe)
        page.locator('#b').fill('')
        page.locator('#batchTerm').fill('sample')
        page.locator('#allow').check()
        with page.expect_response(lambda r:r.url==base+'/run') as reply:
            page.locator('#runBatch').click()
        batch=wait(reply.value.json()['id'])
        assert batch['status']=='completed' and len(batch['cases'])==6
        assert {x['selector'] for x in batch['cases'][1:]}=={'#go','#next','#search','#link','#tab'}
        page.goto(base)
        page.get_by_text('Model and evidence settings').click()
        page.locator('#p').fill(exe)
        page.locator('#u').fill(base+'/sample')
        page.get_by_text('API testing & Postman export').click()
        page.locator('#apiSeconds').fill('1')
        page.get_by_text('Test page APIs').click()
        page.locator('#runOverview').wait_for(timeout=18000)
        page.goto(base+page.locator('#runOverview').get_attribute('href'))
        page.get_by_role('button',name='API analytics').click()
        page.frame_locator('#apis iframe').locator('#waterfall').wait_for()
        page.get_by_role('button',name='Postman & retest').click()
        with page.expect_download() as event:
            page.get_by_text('Postman collection',exact=True).click()
        assert json.loads(event.value.path().read_text())['info']['schema'].endswith('collection.json')
        browser.close()
    server.should_exit=True

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:
        app.REPORTS=Path(tmp)
        mount=next(r for r in app.app.routes if r.path=='/reports')
        mount.app.directory=tmp
        mount.app.all_directories=[tmp]
        smoke()
