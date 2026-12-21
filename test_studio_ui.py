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
        <output id="result">Waiting</output><input type="text"><textarea></textarea><a href="/help">Help</a>"""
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
            assert not errors, errors
            b.close()
    finally:
        for server in servers:server.should_exit=True
