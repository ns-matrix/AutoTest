import asyncio,json,os,threading,time
import pytest,uvicorn
from fastapi.responses import HTMLResponse,Response
import app
from insights import timings
from studio_extra import clean_reply

def test_notes_and_time():
    assert json.loads(clean_reply('Thinking process\n```json\n{"observation":"Visible only"}\n```'))['observation']=='Visible only'
    data=dict(captured='2026-12-16T12:04:40+05:30',timestamps=[],excerpt='Updated 16-Dec-2026 12:03 IST')
    assert timings(data,0,60)[0]['delta_s']==-60

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Set AUTOTEST_BROWSER')
def test_controls(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    site=app.FastAPI()
    limited=[]
    @site.get('/',response_class=HTMLResponse)
    def fixture():
        return """<section id="slides" style="width:400px;padding:30px">
        <button class="slick-prev" aria-label="Previous" onclick="track.style.transform='translateX(0)'">‹</button>
        <div id="track">Index A 200 · Index B 300</div>
        <button class="slick-next" aria-label="Next" onclick="track.style.transform='translateX(50px)'">›</button></section>"""
    @site.post('/v1/chat/completions')
    def model():
        limited.append(1)
        return Response(status_code=429)
    server=uvicorn.Server(uvicorn.Config(site,host='127.0.0.1',port=3868,log_level='error'))
    thread=threading.Thread(target=server.run,daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:break
            time.sleep(.05)
        async def exercise():
            cfg=app.Run(url='http://127.0.0.1:3868/',base_url='',vision=True,vision_url='http://127.0.0.1:3868/v1',mode='selector',selectors=['#slides'],automatic=True,allow_interactions=True,browser_path=os.environ['AUTOTEST_BROWSER'])
            rid=(await app.start(cfg))['id']
            await asyncio.gather(*list(app.jobs))
            run=app.runs[rid]
            assert run['summary']['PASSED']==4,[(x['action'],x['reason']) for x in run['cases']]
            assert len(limited)==1 and run['vision_limited']
            assert (tmp_path/rid/'3-target.jpg').is_file()
            assert '3-target.jpg' in (tmp_path/rid/'index.html').read_text(encoding='utf8')
            for engine in ['playwright','selenium']:
                if engine=='selenium' and not os.getenv('AUTOTEST_CHROMEDRIVER'):continue
                cfg.replay_engine=engine
                replay=(await app.replay(rid,cfg,'TC-003'))['id']
                await asyncio.gather(*list(app.jobs))
                result=app.runs[replay]
                assert result['summary']['target_results']=={'TC-003':'PASSED'},(result.get('error'),[c['reason'] for c in result['cases']])
        asyncio.run(exercise())
    finally:
        server.should_exit=True
        thread.join(5)

def test_notes(monkeypatch):
    async def answer(*args):
        return json.dumps(dict(title='Inspect control',purpose='Read the region',observation='Visibility only.',step_notes=['Check the visible region.']))
    monkeypatch.setattr(app,'ask',answer)
    c=dict(steps=['Locate region'],reason='Visible',action='visible',status='PASSED')
    assert asyncio.run(app.review(app.Run(url='http://localhost'),c))=='Visibility only.'
    assert c['step_notes']==['Check the visible region.']
