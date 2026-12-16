import asyncio,json,os
from datetime import datetime
from pathlib import Path
import app
from insights import delta,timings
from fastapi.responses import HTMLResponse
import pytest
import threading, uvicorn,time

def test_dates():
    data=dict(captured='2026-12-16T05:00:00+00:00',timestamps=[],excerpt='As of 16/12/2026 10:29:00 · 2026-12-15 · 2026-12-16T05:00:00Z')
    checks=timings(data,330,60)
    assert checks[0]['delta_s']==-60 and checks[1]['delta_days']==-1
    assert checks[2]['delta_s']==0

def test_duplicates():
    def sample(values):
        return dict(rows=values,kind='rows',selector='#r',headers=[],count=len(values),truncated=False)
    assert delta(sample(['x','x']),sample(['x']))['removed']==['x']
    assert delta(sample(['a','b']),sample(['b','a']))['reordered']

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Set AUTOTEST_BROWSER')
def test_three_runs(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    site=app.FastAPI()
    rows=['Alpha','Bravo','Charlie','Delta','Echo']
    @site.get('/',response_class=HTMLResponse)
    def fixture():
        return '<section id="report"><time>2001-01-01</time><table><tr><th>Name</th></tr>'+''.join('<tr><td>'+v+'</td></tr>' for v in rows)+'</table></section>'
    @site.post('/v1/chat/completions')
    def chat(payload:dict):
        if "Available tools" in payload["messages"][0]["content"] and len(payload["messages"])==2:
            return {"choices":[{"message":{"content":json.dumps(dict(tool="read_times",case_id="TC-002"))}}]}
        return {'choices':[{'message':{'content':json.dumps(dict(title='Inspect report',purpose='Verify list',observation='Checked the supplied report.'))}}]}
    server=uvicorn.Server(uvicorn.Config(site,host='127.0.0.1',port=3861,log_level='error'))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    try:
        for _ in range(80):
            if server.started:break
            time.sleep(.05)
        async def run(base=None):
            cfg=app.Run(url='http://127.0.0.1:3861/',base_url='http://127.0.0.1:3861/v1',report_selector='#report',browser_path=os.environ['AUTOTEST_BROWSER'],steps=[app.Step(action='visible',selector='#report')])
            res=await app.replay(base,cfg) if base else await app.start(cfg)
            await asyncio.gather(*list(app.jobs))
            rid=res['id']
            data=json.loads((tmp_path/rid/'result.json').read_text())
            assert data['summary']['PASSED']==2,data.get('error')
            assert data['cases'][0]['title']=='Inspect report'
            assert data['analysis_note']=='Checked the supplied report.'
            assert any(x['role']=='Evidence tool' for x in data['logs'])
            assert (tmp_path/rid/'analysis.json').is_file()
            assert (tmp_path/rid/'1-report.jpg').is_file()
            return rid,data
        async def exercise():
            first,a=await run()
            original=(tmp_path/first/'analysis.html').read_bytes()
            rows[:]=['Alpha','Bravo','Foxtrot']
            second,b=await run(first)
            rows[:]=['Alpha','New']
            third,c=await run(second)
            assert len({first,second,third})==3 and c['root_id']==first
            assert (tmp_path/first/'analysis.html').read_bytes()==original
            diff=b['comparisons'][first]['cases']['TC-002']
            assert (diff['old'],diff['new'],diff['added'])==(5,3,['Foxtrot'])
            assert c['comparisons'][first]['cases']['TC-002']['old']==5
            assert c['comparisons'][second]['cases']['TC-002']['old']==3
            assert c['cases'][1]['data']['times'][0]['delta_days']<0
        asyncio.run(exercise())
    finally:
        server.should_exit=True
        thread.join(5)

def test_activity_and_tools():
    from insights import action_changes,evidence_tool
    def sample(key,value):
        return dict(id=key,data=dict(count=1,rows=[value],kind='items',selector='#r',headers=[],truncated=False))
    cases=[sample('a','First'),sample('b','Second')]
    action_changes(cases)
    run=dict(cases=cases,comparisons={})
    change=evidence_tool(run,'compare_values','b')['activity']
    assert change['removed']==['First'] and change['added']==['Second']
    assert evidence_tool(run,'read_values','b')['rows']==['Second']
    assert 'error' in evidence_tool(run,'unsupported','a')
