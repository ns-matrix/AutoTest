import asyncio, json, os, shutil, uuid, html, time, re
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from playwright.async_api import async_playwright
import httpx
from studio import Inspect, inspect
from mapping import correlate
from manual import record_session, observation, PICKER
from features import DISCOVER, THEME, RECORDER, plan, vision, css_color
ROOT=Path(__file__).resolve().parent
REPORTS=ROOT/'reports'; REPORTS.mkdir(exist_ok=True)
app=FastAPI(); app.mount('/reports',StaticFiles(directory=REPORTS),name='reports')
runs={}; jobs=set()
class Step(BaseModel):
    title:str=""
    observe:bool=False
    action:str
    selector:str=''
    value:str=''
    expected_selector:str=''
    expected_text:str=''
    evidence_selector:str=''
    endpoint:str=''
    fields:list[str]=Field(default_factory=list)
class Run(BaseModel):
    url:str
    steps:list[Step]=Field(default_factory=list,max_length=100)
    base_url:str='http://127.0.0.1:31415/v1'
    model:str='auto'
    api_key:str=''
    browser_path:str=''
    mode:str="functional"
    selectors:list[str]=Field(default_factory=list,max_length=100)
    automatic:bool=False
    manual:bool=False
    vision:bool=False
    vision_url:str=""
    vision_model:str=""
    vision_key:str=""
    contextual:bool=False
    max_states:int=Field(default=5,ge=1,le=20)
    allow_interactions:bool=False

def esc(x): return html.escape(str(x))
def redact(x):
    if isinstance(x,dict): return {k:('[REDACTED]' if re.search('password|token|secret|authorization|cookie|api.?key',k,re.I) else redact(v)) for k,v in x.items()}
    if isinstance(x,list): return [redact(v) for v in x[:30]]
    return x[:1000] if isinstance(x,str) else x

def safe_url(url):
    p=urlsplit(url); return p._replace(query='',fragment='',netloc=p.hostname or '').geturl()
async def review(cfg,c):
    if not cfg.base_url: return 'LLM disabled.'
    facts={k:c[k] for k in ('action','selector','status','reason','steps')}; facts['dependencies']=c.get('dependencies',[])[:10]; facts['mapping']=c.get('mapping',[])[:20]; facts['ui_text']=c.get('ui_text','')[:1000]
    try:
        raw=await ask(cfg,[{'role':'system','content':'Return only JSON {"observation":"one concise sentence"} summarizing recorded QA facts. Never invent results.'},{'role':'user','content':json.dumps(facts)}],500);return observation(raw,c['reason'])
    except Exception as e: return 'LLM unavailable: '+type(e).__name__

from studio_extra import active, log, compare
from features import ask
from report import render
from evidence import capture
from dependency import discover, candidates, SNAPSHOT, changes
from upgrade import caption, contextual, vision_config, workflow_groups

async def execute(rid,cfg):
    run=runs[rid]; active.set(run); d=REPORTS/rid; d.mkdir(); pending=set(); api=[]
    try:
        async with async_playwright() as pw:
            path=cfg.browser_path or next((str(p) for p in [Path(os.environ.get('PROGRAMFILES','C:/Program Files'))/'Google/Chrome/Application/chrome.exe',Path(os.environ.get('PROGRAMFILES(X86)','C:/Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe'] if p.exists()),None) or shutil.which('chromium') or shutil.which('google-chrome')
            browser=await pw.chromium.launch(executable_path=path,headless=not cfg.manual) if path else await pw.chromium.launch(channel='chrome',headless=not cfg.manual)
            try:
                page=await browser.new_page(viewport={'width':1280,'height':800})
                async def response(resp):
                    if resp.request.resource_type not in ('fetch','xhr'): return
                    item={'url':safe_url(resp.url),'method':resp.request.method,'status':resp.status,'at':time.time(),'id':f'API-{len(api)+1:04}'}; api.append(item)
                    try:
                        if 'json' in resp.headers.get('content-type','') and int(resp.headers.get('content-length','0'))<=200000: item['json']=redact(await asyncio.wait_for(resp.json(),5))
                    except Exception: item['json']='Unavailable'
                def on_response(resp):
                    t=asyncio.create_task(response(resp)); pending.add(t); t.add_done_callback(pending.discard)
                page.on('response',on_response)
                steps=[Step(action='navigate',value=cfg.url)]+([Step(action='visible',selector=x) for x in dict.fromkeys(cfg.selectors)]+cfg.steps if cfg.mode=='selector' else cfg.steps)
                run['workflow']=[]; seen=set(); states=0
                if cfg.manual:
                    await record_session(page,cfg,run,d,api,pending,render,safe_url);steps=[]
                i=0
                while i<len(steps) and not run.get('stop'):
                    s=steps[i]; i+=1; run['total']=len(steps); run['current']=s.action+' '+s.selector
                    log('Playwright',run['current']); c={'id':f'TC-{i:03}','action':s.action,'selector':s.selector,'expected':s.expected_text or s.expected_selector or 'Action completes','status':'INCONCLUSIVE','reason':'No outcome assertion','steps':[],'api':[]}; start=len(api)
                    run['workflow'].append(s.model_dump()); c['title']=s.title or s.action.title()+' '+s.selector[:80]; before_state={}
                    if s.observe:
                        try: before_state=await page.evaluate(SNAPSHOT)
                        except Exception: pass
                    try:
                        if s.action!='navigate':
                            try:
                                await capture(page,s.evidence_selector or s.selector,d/f'{i}-before.jpg',exact=bool(s.evidence_selector or cfg.mode=='selector')); c['before']=f'{i}-before.jpg'
                                if cfg.contextual:
                                    await contextual(page,s.evidence_selector or s.selector,d/f'{i}-before-context.jpg'); c['before_context']=f'{i}-before-context.jpg'
                            except Exception: pass
                        loc=page.locator(s.selector) if s.selector else None
                        if s.action=='navigate':
                            resp=await page.goto(s.value,wait_until='domcontentloaded',timeout=30000); c['steps'].append('Navigate to '+safe_url(s.value)); c['status']='PASSED' if resp and resp.status<400 else 'FAILED'; c['reason']='Document HTTP '+str(resp.status if resp else 'unknown')
                        elif s.action=='visible':
                            await loc.wait_for(state='visible',timeout=5000); c['steps'].append('Verify target visibility'); c['status']='PASSED'; c['reason']='Target visible'
                        elif s.action in ('click','fill','press'):
                            if not cfg.allow_interactions: c['status']='SKIPPED'; c['reason']='Interactions not authorized'
                            else:
                                if s.action=='click': await loc.click(timeout=8000)
                                elif s.action=='fill': await loc.fill(s.value,timeout=8000)
                                else: await loc.press(s.value,timeout=8000)
                                c['steps'].append(s.action+' on '+s.selector); c['reason']='Action completed; outcome not asserted'
                                if s.expected_selector:
                                    target=page.locator(s.expected_selector); await target.wait_for(state='visible',timeout=8000)
                                    if s.expected_text and s.expected_text not in await target.inner_text(): raise AssertionError('Expected text not found')
                                    c['steps'].append('Verify expected output'); c['status']='PASSED'; c['reason']='Expected output verified'
                        else: c['status']='SKIPPED'; c['reason']='Unsupported action'
                    except Exception as e: c['status']='FAILED'; c['reason']=str(e)[:500]
                    await asyncio.sleep(.8)
                    if s.observe and c['status'] not in ('FAILED','SKIPPED'):
                        try:
                            c['dependencies']=changes(before_state,await page.evaluate(SNAPSHOT)); c['reason']='Action executed; '+str(len(c['dependencies']))+' observed component changes; functional expectation not independently verified'
                            c['expected']='Observe component response to '+s.action
                            c['status']='INCONCLUSIVE'
                            for n,edge in enumerate(c['dependencies'][:4]):
                                try:
                                    name=f'{i}-dependency-{n}.jpg'; await capture(page,edge['target'],d/name,exact=True); edge['image']=name
                                except Exception: pass
                        except Exception: pass
                    try:
                        if s.action!='navigate':
                            region=page.locator(s.evidence_selector or s.expected_selector or s.selector).first
                            c['ui_text']=await capture(page,s.evidence_selector or s.expected_selector or s.selector,d/f'{i}-after.jpg',exact=bool(s.evidence_selector or cfg.mode=='selector')); c['after']=f'{i}-after.jpg'
                            if cfg.contextual:
                                await contextual(page,s.evidence_selector or s.expected_selector or s.selector,d/f'{i}-after-context.jpg'); c['after_context']=f'{i}-after-context.jpg'
                    except Exception: pass
                    if pending: await asyncio.wait(list(pending),timeout=6)
                    c['api']=api[start:]; c['mapping']=correlate(c['api'],c.get('ui_text',''),s.endpoint,s.fields) if c.get('ui_text') and s.endpoint and s.fields else []; c['mapping_scope']='Candidate matches from captured responses; explicit fields required for completeness';
                    if s.fields and (not c['mapping'] or any(r['status']!='MATCH' for r in c['mapping']) or not set(s.fields)<=set(r['path'] for r in c['mapping'])):
                        c['status']='INCONCLUSIVE' if c['status']!='FAILED' else 'FAILED'; c['reason']+='; required API fields not fully verified'
                    run['cases'].append(c); run['done']=i; log('Result',c['status']+' '+c['reason']); c['ai']=await review(cfg,c); run['reviewed']+=1; render(run,d)
                    if i==1:
                        try:
                            run['theme']=await page.evaluate(THEME)
                            logo=page.locator('header img, img[alt*=logo i], img[src*=logo i]').first
                            if await logo.count():await logo.screenshot(path=str(d/'brand.png'),timeout=3000)
                        except Exception:pass
                    if i==1 and cfg.mode=='selector' and cfg.allow_interactions and cfg.automatic:
                        found=[x async for x in discover(page,cfg.selectors)]; steps.extend(Step(**x) for x in candidates(found)); run['total']=len(steps)
                    if cfg.automatic and cfg.mode!='selector' and s.action in ('navigate','click','press') and states<cfg.max_states:
                        items=await page.evaluate(DISCOVER)
                        if cfg.mode=='selector':
                            items=[x for x in items if await page.locator(x['selector']).evaluate('(e,ss)=>ss.some(s=>{try{return !!e.closest(s)}catch{return false}})',cfg.selectors)]
                        signature=json.dumps([(x['selector'],x['label']) for x in items])
                        if signature not in seen:
                            seen.add(signature);states+=1
                            run['discovered']=run.get('discovered',[])+[items]
                            if cfg.allow_interactions:
                                try: proposed=await plan(cfg,items)
                                except Exception as e:run['planning_error']=type(e).__name__;proposed=[]
                                if not proposed:proposed=[{'action':'click','selector':x['selector']} for x in items if x['role']=='tab'][:5]
                                proposed=proposed+[{'action':'visible','selector':x['selector']} for x in items[:30] if x['selector'] not in {p['selector'] for p in proposed}]
                                steps.extend(Step(**x) for x in proposed)
                                proposed=[]
                                steps.extend(Step(**x) for x in proposed[:12])
                            else:steps.extend(Step(action='visible',selector=x['selector']) for x in items[:100])
                            run['total']=len(steps)
                if not cfg.manual: run['cases']=run['cases'] if any(s.get('observe') for s in run['workflow']) else workflow_groups(run['cases'])
                for j,c in enumerate(run['cases']):
                    if cfg.manual and c.get('ui_text'): c['mapping']=correlate(c.get('api',[]),c['ui_text'])
                    run['current']='LLM review'; run['reviewed']=j; c['ai']=c.get('ai') or await review(cfg,c); c['visual']=await vision(vision_config(cfg),c,d) if cfg.vision and (cfg.vision_url or cfg.base_url) else 'Vision analysis disabled';  
                    if cfg.vision:
                        for phase in ('before','after','before_context','after_context'):
                            if c.get(phase): c[phase+'_caption']=await caption(cfg,d,c[phase],phase)
                    run['reviewed']=j+1; render(run,d)
                run['api_inventory']=api; run['status']='stopped' if run.get('stop') and not cfg.manual else 'completed'
                try:
                    from features import ask
                    facts=[{k:c.get(k) for k in ('id','status','reason','ai')} for c in run['cases']]
                    run['conclusion']=observation(await ask(cfg,[{'role':'system','content':'Return only JSON with observation: a concise QA conclusion based on supplied verdicts, no invented findings.'},{'role':'user','content':json.dumps(facts)[:12000]}]),'See recorded verdicts and reasons.') if cfg.base_url else 'LLM disabled.'
                except Exception:run['conclusion']='LLM conclusion unavailable; see recorded verdicts.'
            finally: await browser.close()
    except Exception as e: run['status']='error'; run['error']=str(e)[:1000]; run['conclusion']='Execution interrupted: '+str(e)[:300]+'; completed cases retained.'
    finally:
        if run.get('baseline'):
            old=json.loads((REPORTS/run['baseline']/'result.json').read_text(encoding='utf8'));run['comparison']=compare(old['cases'],run['cases'])
            try: run['regression_summary']=observation(await ask(cfg,[{'role':'system','content':'Return JSON with observation summarizing only supplied old/new QA differences.'},{'role':'user','content':json.dumps(run['comparison'])[:12000]}]),'See comparison table.')
            except Exception:run['regression_summary']='AI comparison unavailable.'
        render(run,d); (d/'result.json').write_text(json.dumps(run,indent=2),encoding='utf8')
@app.post('/run')
async def start(cfg:Run):
    if urlsplit(cfg.url).scheme not in ('http','https'): raise HTTPException(400,'HTTP(S) URL required')
    if any(r['status']=='running' for r in runs.values()): raise HTTPException(409,'Run already active')
    rid=uuid.uuid4().hex[:12]; runs[rid]={'url':safe_url(cfg.url),'status':'running','cases':[],'done':0,'total':1+len(cfg.steps),'reviewed':0,'current':'Starting','mode':cfg.mode}; t=asyncio.create_task(execute(rid,cfg)); jobs.add(t); t.add_done_callback(jobs.discard); return {'id':rid}
@app.get('/status/{rid}')
def status(rid:str):
    if rid not in runs: raise HTTPException(404)
    return runs[rid]
@app.get('/',response_class=HTMLResponse)
def home(): return (ROOT/'index.html').read_text()

@app.post('/stop/{rid}')
def stop(rid:str):
    if rid not in runs:raise HTTPException(404)
    runs[rid]['stop']=True;return {'ok':True}
@app.post('/replay/{rid}')
async def replay(rid:str,cfg:Run):
    if not re.fullmatch('[a-f0-9]{12}',rid):raise HTTPException(400)
    p=REPORTS/rid/'result.json'
    if not p.exists():raise HTTPException(404)
    old=json.loads(p.read_text(encoding='utf8'))
    if 'manual_events' in old:raise HTTPException(400,'Manual replay requires explicit input and selector review')
    cfg.url=old.get('workflow',[{'value':old['url']}])[0]['value'];cfg.steps=[Step(**s) for s in old.get('workflow',[])[1:]];cfg.automatic=False;cfg.manual=False;cfg.mode='functional'
    result=await start(cfg);runs[result['id']]['baseline']=rid;return result

@app.post("/inspect")
async def inspect_route(cfg:Inspect):
    try:return await inspect(cfg)
    except HTTPException:raise
    except Exception as e:raise HTTPException(400,str(e)[:500])

@app.post('/pick')
async def pick(cfg:Inspect):
    if urlsplit(cfg.url).scheme not in ('http','https'):raise HTTPException(400,'HTTP(S) required')
    async with async_playwright() as pw:
        path=cfg.browser_path or shutil.which('chromium') or shutil.which('google-chrome')
        browser=await pw.chromium.launch(executable_path=path,headless=False) if path else await pw.chromium.launch(channel='chrome',headless=False)
        try:
            page=await browser.new_page(); future=asyncio.get_running_loop().create_future()
            def picked(source,event):
                if not future.done():future.set_result(event)
            await page.expose_binding('qaPick',picked);await page.add_init_script('('+PICKER+')()');await page.goto(cfg.url);return await asyncio.wait_for(future,120)
        finally:await browser.close()

class ChatRequest(BaseModel):
    base_url:str
    model:str='auto'
    api_key:str=''
    messages:list[dict]=Field(max_length=30)
@app.post('/chat')
async def chat_route(cfg:ChatRequest):
    try:return {'reply':await ask(cfg,cfg.messages,800)}
    except httpx.HTTPStatusError as e:raise HTTPException(502,'Model endpoint HTTP '+str(e.response.status_code))
    except Exception as e:raise HTTPException(502,type(e).__name__)
@app.get('/history')
def history():
    out=[]
    for p in sorted(REPORTS.glob('*/result.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:
            r=json.loads(p.read_text(encoding='utf8'));out.append({'id':p.parent.name,'url':r['url'],'status':r['status']})
        except Exception:pass
    return out
