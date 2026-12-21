"""Scoped browser capture and read-only availability checks."""
import os,time,json,re,asyncio
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl,urljoin
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
import httpx,typer,yaml
from playwright.async_api import async_playwright
from .core import SAFE,origin,normalize,build,write,render

app=typer.Typer(pretty_exceptions_enable=False)
BANNER='Only scan systems you own or are authorized to test.'

def record(method:str,url:str,**kw)->dict:
    return dict(url=origin(url)+normalize(url),method=method,query=[k for k,v in parse_qsl(urlsplit(url).query,keep_blank_values=True)],**kw)

def spec_rows(file:Path,target:str)->list:
    spec=yaml.safe_load(file.read_text(encoding='utf8'))
    return [record(method.upper(),target+'/'+path.lstrip('/'),source='spec') for path,methods in spec['paths'].items()
            for method in methods if method.lower() in ('get','head','options','post','put','patch','delete')]

def check_body(row:dict,body:bytes,headers:dict)->None:
    typ=headers.get('content-type','').split(';')[0].lower()
    issues=row.setdefault('issues',[])
    if re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+',typ):row['type']=typ
    if headers.get('access-control-allow-origin')=='*':issues.append('Wildcard CORS')
    if 'cache-control' not in headers:issues.append('No cache policy')
    if 'x-content-type-options' not in headers:issues.append('No nosniff header')
    if not body and row['status']==200 and row['method']=='GET':issues.append('Empty 200')
    if b'Traceback (most recent call last)' in body:issues.append('Traceback text')
    if 'json' in typ or body.lstrip().startswith((b'{',b'[')):
        try:data=json.loads(body)
        except (ValueError,UnicodeError,RecursionError):issues.append('Invalid JSON');return
        if 'json' not in typ:issues.append('Unexpected content type')
        if isinstance(data,dict):
            row['schema']={k:type(v).__name__ for k,v in list(data.items())[:60] if re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,35}',k)}
            if any(re.search('token|secret|password|email',k,re.I) for k in data):issues.append('Sensitive field names')
            if {'page','next','cursor'}&data.keys():issues.append('Pagination fields')

def headers_for(auth_file:Path|None,target:str)->dict:
    if not auth_file:return {}
    cfg=yaml.safe_load(auth_file.read_text())
    if cfg['origin']!=target:raise typer.BadParameter('Auth origin must exactly match target')
    secret=os.environ[cfg['env']]
    if cfg['type']=='bearer':return {'Authorization':'Bearer '+secret}
    if cfg['type']=='api-key':return {'X-API-Key':secret}
    if cfg['type']=='basic':
        import base64
        return {'Authorization':'Basic '+base64.b64encode(secret.encode()).decode()}
    raise typer.BadParameter('Unsupported auth type')

async def capture(url:str,window:int,headers:dict)->tuple:
    target=origin(url)
    blocked=set()
    events=[]
    timing={}
    urls={}
    async with async_playwright() as pw:
        browser=await pw.chromium.launch(executable_path=os.getenv('AUTOTEST_BROWSER') or None,
            args=['--disable-background-networking','--disable-quic','--disable-component-update','--dns-prefetch-disable'])
        ctx=await browser.new_context(service_workers='block')
        async def route(r):
            req=r.request
            try:same=origin(req.url)==target
            except ValueError:same=False
            if not same:
                blocked.add('off-origin')
                return await r.abort()
            api=req.resource_type in ('xhr','fetch','eventsource')
            if api:
                row=record(req.method,req.url,status=None,time=datetime.now(timezone.utc).isoformat())
                from .templates import capture as capture_template
                try:row['template']=capture_template(req,f'API-{len(events)+1:04}')
                except Exception:pass
                events.append(row)
                if req.method in SAFE:urls[req]=row
            if req.method not in SAFE:return await r.abort()
            try:
                res=await r.fetch(max_redirects=0,timeout=15000)
                if 300<=res.status<400 and 'location' in res.headers:
                    blocked.add('redirect')
                    return await r.abort()
                await r.fulfill(response=res)
            except Exception:
                blocked.add('request error')
                try:await r.abort()
                except Exception:pass
        async def ws(socket):
            blocked.add('websocket')
            await socket.close()
        await ctx.route('**/*',route)
        await ctx.route_web_socket('**/*',ws)
        def response(resp):
            if resp.request in urls:urls[resp.request]['status']=resp.status
        def finished(req):
            if req not in urls:return
            t=req.timing
            if t['responseEnd']>=0:urls[req]['ms']=round(t['responseEnd'],2)
            if t['responseStart']>=0:urls[req]['ttfb']=round(t['responseStart'],2)
        def failed(req):
            if req in urls:urls[req]['error']='transport'
        ctx.on('requestfinished',finished)
        ctx.on('requestfailed',failed)
        ctx.on('response',response)
        page=await ctx.new_page()
        try:
            await page.goto(url,wait_until='domcontentloaded',timeout=20000)
            await page.mouse.wheel(0,700)
            await page.wait_for_timeout(window*1000)
            from .core import navigation
            timing=await navigation(page)
        except Exception:blocked.add('navigation error')
        await browser.close()
    return events,list(dict.fromkeys((r.method,r.url) for r in urls if r.resource_type!='eventsource')),sorted(blocked),timing

async def sample(client:httpx.AsyncClient,method:str,url:str)->dict:
    row=record(method,url,source='sample',time=datetime.now(timezone.utc).isoformat(),status=None)
    start=time.monotonic()
    delay=0
    try:
        async with client.stream(method,url) as resp:
            h=resp.headers
            row.update(status=resp.status_code,ttfb=round((time.monotonic()-start)*1000))
            if h.get('content-encoding') in ('gzip','br','deflate','zstd'):row['encoding']=h['content-encoding']
            try:row['delta']=round(time.time()-parsedate_to_datetime(h['date']).timestamp(),3)
            except (ValueError,TypeError,KeyError,OverflowError):pass
            if resp.status_code in (429,503):
                value=h.get('retry-after','')
                try:delay=int(value) if value.isdecimal() else max(0,parsedate_to_datetime(value).timestamp()-time.time())
                except (ValueError,TypeError,OverflowError):delay=1
            buf=bytearray()
            async for block in resp.aiter_bytes(65536):
                buf.extend(block)
                if len(buf)>1048576:break
            row['size']=len(buf)
            if len(buf)<=1048576:check_body(row,bytes(buf),h)
            else:row['issues']=['Over 1 MiB']
    except httpx.HTTPError as exc:
        row.update(status=None,error='timeout' if isinstance(exc,httpx.TimeoutException) else 'TLS' if 'SSL' in str(exc) else 'connection')
    row['ms']=round((time.monotonic()-start)*1000,2)
    return row,delay

async def scan_live(url,window,runs,rate,headers,out):
    rows,targets,blocked,timing=await capture(url,window,headers)
    write(out/'network.json',dict(origin=origin(url),blocked=blocked,scope='Playwright routing and HTTP sampler only'))
    write(out/'capture.har',{'log':{'version':'1.2','creator':{'name':'API Scout','version':'1'},'entries':[
        dict(startedDateTime=r['time'],time=r.get('ms',0),_missingTiming='ms' not in r,request=dict(method=r['method'],url=r['url'],httpVersion='',headers=[],cookies=[],queryString=[dict(name=k,value='') for k in r['query']],headersSize=-1,bodySize=-1),
        response=dict(status=r['status'] or 0,statusText='',httpVersion='',headers=[],cookies=[],content=dict(size=0,mimeType=''),redirectURL='',headersSize=-1,bodySize=-1),
        cache={},timings=dict(send=0,wait=r.get('ms',0),receive=0)) for r in rows]}})
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=10,headers=headers) as client:
        seen=set()
        for method,address in targets:
            key=(method,normalize(address))
            if key in seen or origin(address)!=origin(url) or method not in SAFE:continue
            seen.add(key)
            for n in range(runs):
                row,delay=await sample(client,method,address)
                rows.append(row)
                if delay>60:return rows,timing
                await asyncio.sleep(max(1/rate,delay,2**min(n,5) if delay else 0))
    return rows,timing

@app.command()
def scan(url:str,out:Path=Path('out'),runs:int=typer.Option(5,min=0,max=30),rate:int=typer.Option(5,min=1,max=10),
         window:int=typer.Option(3,min=1,max=30),spec:Path|None=None,spec_only:bool=False,baseline:Path|None=None,
         auth_file:Path|None=None,config:Path|None=None,offline_check:bool=False):
    typer.echo(BANNER)
    target=origin(url)
    start=time.monotonic()
    out.mkdir(parents=True,exist_ok=True)
    limit=int(yaml.safe_load(config.read_text())['slow_ms']) if config else 1000
    if spec_only and not spec:raise typer.BadParameter('Provide --spec')
    rows=spec_rows(spec,target) if spec else []
    timing={}
    if not spec_only:
        observed,timing=asyncio.run(scan_live(url,window,runs,rate,headers_for(auth_file,target),out))
        rows+=observed
    build(out,rows,limit,baseline,navigation=timing,target=target,duration=round(time.monotonic()-start,2))
    typer.echo(str(out/'report.html'))
    if offline_check and not spec_only:offline_check_run(out)

@app.command('offline-check')
def offline_check_run(out:Path=Path('out')):
    log=json.loads((out/'network.json').read_text())
    typer.echo(log)
    if log['blocked']:raise typer.Exit(1)

@app.command()
def report(out:Path):
    render(out,json.loads((out/'report.json').read_text(encoding='utf8')))

@app.command('import-har')
def import_har(file:Path,out:Path=Path('out'),baseline:Path|None=None):
    rows=[]
    for e in json.loads(file.read_text(encoding='utf8'))['log']['entries']:
        req=e['request']
        if not req['url'].startswith(('http://','https://')):continue
        r=record(req['method'],req['url'],source='HAR',time=e.get('startedDateTime'),status=e['response']['status'],ms=None if e.get('_missingTiming') else e.get('time'))
        r['query']+= [x['name'] for x in req.get('queryString',[])]
        rows.append(r)
    build(out,rows,baseline=baseline)

if __name__=='__main__':app()
