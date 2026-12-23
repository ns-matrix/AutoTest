"""Exercise the actual model adapter and report with loopback fixtures."""
import json, os, threading, time
import pytest, uvicorn, httpx
from playwright.sync_api import sync_playwright, expect
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
import app

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Set AUTOTEST_BROWSER for UI smoke')
def test_connection_plan_evidence():
    fixture=FastAPI()
    @fixture.get('/',response_class=HTMLResponse)
    def page():
        return """<button class="cta" id="open" aria-controls="result" onclick="document.querySelector('#result').textContent='Ready'">Open</button>
        <output id="result">Waiting</output><input type="text"><textarea></textarea><a href="/help">Help</a><script>document.querySelector('#open').addEventListener('click',()=>{
          for(const src of ['/good.png','/bad.webp','/missing.jpg']){const img=new Image();img.width=60;img.height=40;img.src=src;document.body.append(img)}
        })</script>"""
    @fixture.get('/toggle',response_class=HTMLResponse)
    def toggle():
        return '''<button id="menu" aria-expanded="false" onclick="this.setAttribute('aria-expanded','true')">Menu</button>
        <button id="static">Other</button>'''
    @fixture.get('/good.png')
    def good():
        from fastapi.responses import Response
        from base64 import b64decode
        return Response(b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIW2P4//8/AwAI/AL+X8jx0gAAAABJRU5ErkJggg=='),media_type='image/png')
    @fixture.get('/bad.webp')
    def corrupt():
        from fastapi.responses import Response
        return Response(b'corrupt',media_type='image/webp')
    @fixture.post('/v1/chat/completions')
    async def respond(request:Request):
        assert request.headers.get('Authorization')=='Bearer local-fixture'
        messages=(await request.json())['messages']
        text='OK'
        if 'integer control IDs' in messages[0]['content']:
            rows=json.loads(messages[-1]['content'])['items']
            text=json.dumps([next(x['id'] for x in rows if x['tag']=='button'),99999])
        elif len(messages)>1:
            text='{"title":"Open","purpose":"Check output","observation":"Recorded","step_notes":[]}'
        return {'choices':[{'message':{'content':text}}]}
    base='http://127.0.0.1:3874'
    target='http://127.0.0.1:3875'
    servers=[]
    try:
        for port,api in [(3874,app.app),(3875,fixture)]:
            server=uvicorn.Server(uvicorn.Config(api,host='127.0.0.1',port=port,log_level='error'))
            servers.append(server)
            threading.Thread(target=server.run,daemon=True).start()
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
        with sync_playwright() as pw:
            exe=os.environ['AUTOTEST_BROWSER']
            b=pw.chromium.launch(executable_path=exe)
            p=b.new_page()
            p.set_default_timeout(6000)
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto(base+'/?tab=settings')
            p.fill('#endpointSetting',target+'/v1')
            p.fill('#secretSetting','local-fixture')
            p.click('#saveSetting')
            assert 'local-fixture' not in p.evaluate('JSON.stringify(localStorage)')
            p.click('#probeModel')
            expect(p.locator('#llmState')).to_contain_text('Connected')
            for path in ['/dashboard','/logs','/client','/?tab=start']:
                p.goto(base+path)
                expect(p.locator('#llmState')).to_contain_text('Connected')
            p.eval_on_selector('#p','(node,value)=>node.value=value',exe)
            p.fill('#pilotUrl',target)
            p.click('#buildPlan')
            expect(p.locator('#proposal input:checked')).to_have_count(4,timeout=15000)
            p.check('#tryText')
            p.click('#buildPlan')
            expect(p.locator('#proposal label').filter(has_text='fill ·')).to_have_count(2,timeout=15000)
            p.fill('#goal','Check Open')
            p.check('#allScope')
            p.click('#buildPlan')
            expect(p.locator('#proposal label').filter(has_text='★')).to_have_count(1,timeout=15000)
            expect(p.locator('#proposal input:checked')).to_have_count(4)
            p.fill('#matchCase','cta')
            p.click('#matchOnly')
            expect(p.locator('#proposal input:checked')).to_have_count(1)
            p.select_option('#matchAction','fill')
            p.click('#matchAdd')
            expect(p.locator('#proposal input:checked')).to_have_count(3)
            p.uncheck('#allScope')
            p.click('#buildPlan')
            expect(p.locator('#proposal input:checked')).to_have_count(1,timeout=15000)
            p.locator('#proposal label').filter(has_text='fill ·').first.click()
            p.click('#pilotRun')
            expect(p.locator('#pilotNote')).to_contain_text('authorize')
            p.check('#approve')
            with p.expect_response(base+'/run') as reply:p.click('#pilotRun')
            rid=reply.value.json()['id']
            with httpx.Client(trust_env=False) as client:
                for _ in range(100):
                    result=client.get(base+'/overview/'+rid)
                    if result.is_success and result.json()['status']=='completed':break
                    time.sleep(.2)
            assert any(c['action']=='fill' and c['status']=='PASSED' for c in result.json()['cases'])
            case=next(c for c in result.json()['cases'] if c['selector']=='#open')
            assert case['element']['classes']==['cta'] and case['selector']=='#open'
            assert all(any(k in img for img in case['evidence']) for k in ['-before.','-after.'])
            p.goto(base+'/dashboard?run='+rid+'&view=cases')
            expect(p.locator('article').filter(has_text='#open').locator('img')).to_have_count(2)
            rows=result.json()['media']
            assert any(x['kind']=='DOM' and x['result']=='PASSED' and x['url'].endswith('good.png') for x in rows),rows
            assert any(x['kind']=='DOM' and x['result']=='FAILED' and x['url'].endswith('bad.webp') for x in rows)
            assert any(x.get('status')==404 and x['result']=='FAILED' for x in rows)
            p.click('[data-page=images]')
            expect(p.locator('#images')).to_contain_text('missing.jpg')
            expect(p.locator('#images img[alt="Captured image"]').first).to_be_visible()
            card=p.locator('#images article').filter(has_text='good.png').first
            card.get_by_text('Retry image GET').click()
            expect(card.locator('img[alt="New response"]')).to_be_visible()
            expect(p.locator('#images img[alt="Broken image location"]').first).to_be_visible()
            p.goto(base+'/client')
            p.fill('#url',target+'/good.png')
            p.click('#send')
            expect(p.locator('#result img')).to_be_visible()
            assert all(not r.get('preview') for r in rows if r['result']=='FAILED')
            p.goto(base+'/reports/'+rid+'/index.html')
            expect(p.locator('img[alt="Captured thumbnail"]').first).to_be_visible()
            expect(p.locator('#backendState')).to_contain_text('online')
            expect(p.locator('#images')).to_contain_text('Image checks')
            with httpx.Client(trust_env=False) as client:
                toggle_id=client.post(base+'/run',json=dict(url=target+'/toggle',mode='selector',base_url='',browser_path=exe,
                    allow_interactions=True,steps=[dict(action='click',selector=x,observe=True) for x in ['#menu','#static']])).json()['id']
                for _ in range(150):
                    res=client.get(base+'/overview/'+toggle_id)
                    if res.is_success and res.json()['status']=='completed':break
                    time.sleep(.2)
                _,menu,static=res.json()['cases']
                assert menu['status']=='PASSED' and 'aria-expanded' in menu['reason']
                assert static['status']=='INCONCLUSIVE'
            assert not errors, errors
            b.close()
    finally:
        for server in servers:server.should_exit=True
