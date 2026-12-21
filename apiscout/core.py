"""Build a data-minimized inventory from observed or explicitly supplied records."""
import csv,json,re,statistics,math
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from datetime import datetime,timezone
from .templates import apply
from copy import deepcopy
from collections import Counter,defaultdict
from jinja2 import Environment,FileSystemLoader
from jsonschema import Draft7Validator

ROOT=Path(__file__).parent
SAFE={'GET','HEAD','OPTIONS'}
def origin(url:str)->str:
    p=urlsplit(url)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or '\\' in p.netloc:
        raise ValueError('Expected HTTP(S) origin without credentials')
    host=p.hostname.encode('idna').decode()
    if ':' in host:host='['+host+']'
    return p.scheme+'://'+host+(':'+str(p.port) if p.port and p.port!={'http':80,'https':443}[p.scheme] else '')

def normalize(url:str)->str:
    parts=[]
    for s in urlsplit(url).path.split('/'):
        if not s:continue
        if (re.fullmatch(r'\d+|[a-fA-F0-9-]{16,}|\{.*\}|REDACTED',s) or
            not re.fullmatch(r'[a-zA-Z0-9_.~-]{1,32}',s) or
            (parts and parts[-1].lower() in ('reset','token','secret','session','key','password'))):
            s='{id}'
        parts.append(s)
    return '/'+ '/'.join(parts)

def stats(values:list)->dict:
    a=sorted(x for x in values if x is not None and x>=0)
    if not a:return {}
    return dict(min=min(a),avg=round(statistics.mean(a),2),std=round(statistics.pstdev(a),2),
                **{'p'+str(p):a[math.ceil(len(a)*p/100)-1] for p in (50,95,99)})

def classify(method:str,samples:list,limit:int)->str:
    codes=[0 if s.get('error') else s.get('status') or 0 for s in samples]
    if method not in SAFE and not any(x.get('status') or x.get('error') for x in samples):return 'Not testable'
    if not samples:return 'Unknown'
    if all(x in (401,403) for x in codes):return 'Auth-required'
    good=sum(200<=x<300 or x==304 for x in codes)
    if not good:return 'Failing' if any(codes) or any(s.get('error') for s in samples) else 'Unknown'
    if good<len(samples) or stats([s.get('ms') for s in samples]).get('p95',0)>limit:return 'Degraded'
    return 'Healthy'

def inventory(rows:list,limit:int)->list:
    groups={}
    for r in rows:
        try:host=origin(r['url'])
        except ValueError:continue
        method=r['method'].upper()
        if not re.fullmatch('[A-Z]+',method):continue
        path=normalize(r['url'])
        key=f'{method} {host}{path}'
        e=groups.setdefault(key,dict(key=key,host=host,path=path,method=method,sources=[],query=[],samples=[],issues=[]))
        for name,vals in [('sources',[r.get('source','browser')]),('query',r.get('query',[])),('issues',r.get('issues',[]))]:
            for v in vals:
                if name=='query' and not re.fullmatch('[a-zA-Z_][a-zA-Z_0-9.-]{0,48}',v):continue
                if v not in e[name]:e[name].append(v)
        if r.get('source')!='spec':
            e['samples'].append({'source':r.get('source','browser'),**{k:r[k] for k in ('status','ms','size','ttfb','time','delta','error','schema','encoding','type','case','template') if k in r}})
    for e in groups.values():
        samples=e['samples']
        e['state']=classify(e['method'],samples,limit)
        e['latency']=stats([s.get('ms') for s in samples])
        e['codes']=dict(Counter(str(s.get('status') or 'no response') for s in samples))
        e['rate']=round(100*sum(not s.get('error') and (200<=(s.get('status') or 0)<300 or s.get('status')==304) for s in samples)/len(samples),1) if samples else None
        if len({str(x['schema']) for x in samples if 'schema' in x})>1:e['issues'].append('Schema drift')
        if e['host'].startswith('http:'):e['issues'].append('Plain HTTP')
    return list(groups.values())

def write(path:Path,data:dict)->None:
    path.write_text(json.dumps(data,indent=2),encoding='utf8')

def postman(out:Path,items:list,limit:int)->None:
    out.mkdir(exist_ok=True)
    folders=defaultdict(lambda:defaultdict(list))
    env={'latencyMs':str(limit),'token':''}
    variants=[]
    for n,e in enumerate(items):
        host=e['host']
        folders.setdefault(host,defaultdict(list))
        position=list(folders).index(host)+1
        base='baseUrl'+(str(position) if position>1 else '')
        env[base]=host
        def var(key):
            name=f'r{n}_{key}'
            env[name]=''
            return '{{'+name+'}}'
        path='/'.join(var('id'+str(i)) if x=='{id}' else x for i,x in enumerate(e['path'].split('/')))
        q='&'.join(k+'='+var('q'+str(i)) for i,k in enumerate(e['query']))
        request=dict(method=e['method'],url='{{'+base+'}}'+path+('?'+q if q else ''),
                     header=[dict(key='Authorization',value='Bearer {{token}}',disabled=True)])
        if e['method'] in ('POST','PUT','PATCH'):request['body']=dict(mode='raw',raw=var('body'))
        tests=['pm.test("HTTP success",()=>pm.expect(pm.response.code === 304 || (pm.response.code >= 200 && pm.response.code < 300)).to.be.true)',
               'pm.test("Latency",()=>pm.expect(pm.response.responseTime).to.be.at.most(Number(pm.environment.get("latencyMs"))))']
        schema=next((s['schema'] for s in e['samples'] if 'schema' in s),None)
        if schema is not None:
            tests.append('pm.test("JSON",()=>pm.expect(pm.response.headers.get("Content-Type")).to.include("json"))')
            if schema:tests.append('pm.test("Keys",()=>pm.expect(pm.response.json()).to.include.keys('+json.dumps(list(schema))+'))')
        group=folders[host][path.split('/')[1] or 'root']
        variants.append([])
        captures=[s for s in e['samples'] if s.get('template')] or [{}]
        for sample in captures:
            entry=deepcopy(request)
            t=sample.get('template')
            title=e['method']+' '+e['path']
            if t:
                apply(entry,t,env,sample.get('case'))
                title+=' · '+t['id']+' · '+(sample.get('case') or 'run')
            item=dict(name=title,request=entry,event=[dict(listen='test',script=dict(type='text/javascript',exec=tests))])
            group.append(item)
            variants[-1].append(item)
    collection=dict(info=dict(name='API Scout',schema='https://schema.getpostman.com/json/collection/v2.1.0/collection.json'),
        item=[dict(name=h,item=[dict(name=k,item=v) for k,v in groups.items()]) for h,groups in folders.items()])
    Draft7Validator(json.loads((ROOT/'schema.json').read_text())).validate(collection)
    write(out/'collection.json',collection)
    write(out/'environment.json',dict(name='API Scout',_postman_variable_scope='environment',values=[
        dict(key=k,value=v,enabled=True,type='secret' if k=='token' or k.startswith('API_') else 'default') for k,v in env.items()]))
    return variants

def render(out:Path,data:dict)->None:
    items=data['items']
    for e in items:
        samples=e['samples']
        parts=e['path'].strip('/').split('/')
        e['category']=next((p for p in parts if p and p!='{id}' and not re.fullmatch(r'api|v[0-9]+',p,re.I)),'root')
        e['cases']=sorted({s['case'] for s in samples if s.get('case')})
        e['calls']=len(samples)
        e['timed']=len([s for s in samples if s.get('ms') is not None and s['ms']>=0])
        e['failures']=sum(bool(s.get('error')) or (s.get('status') or 0)>=400 for s in samples)
        e['ttfb']=stats([s.get('ttfb') for s in samples])
    spec=[e for e in items if 'spec' in e['sources']]
    matched=sum(bool(e['samples']) for e in spec)
    data['coverage']=dict(documented=len(spec),matched=matched,observed=sum(bool(e['samples']) for e in items),
        percent=round(100*matched/len(spec),1) if spec else None,requests=sum(e['calls'] for e in items),
        timed=sum(e['timed'] for e in items),failures=sum(e['failures'] for e in items))
    write(out/'report.json',data)
    variants=postman(out/'postman',items,data['limit'])
    collection=json.loads((out/'postman/collection.json').read_text(encoding='utf8'))
    requests=[group[0] for group in variants]
    from zipfile import ZipFile,ZIP_DEFLATED
    with ZipFile(out/'postman.zip','w',ZIP_DEFLATED) as bundle:
        for name in ('collection.json','environment.json'):
            bundle.write(out/'postman'/name,name)
    template=Environment(loader=FileSystemLoader(ROOT),autoescape=True).get_template('report.j2')
    (out/'report.html').write_text(template.render(d=data,items=items,variants=variants,requests=requests,info=collection["info"]),encoding='utf8')
    keys=['method','host','path','state','rate','category','cases','calls','failures','timed','latency','ttfb','codes','issues']
    with (out/'endpoints.csv').open('w',newline='',encoding='utf8') as f:
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore')
        w.writeheader()
        w.writerows(items)
    (out/'report.md').write_text('# API Scout · '+str(data['score'])+' / 100\n\n'+str(data['counts'])+'\n\n'+'\n'.join(
        '- '+x['state']+' · '+x['key']+' · '+str(x['codes']) for x in items),encoding='utf8')

def build(out:Path,rows:list,limit:int=1000,baseline:Path|None=None,**meta)->None:
    out.mkdir(parents=True,exist_ok=True)
    items=inventory(rows,limit)
    counts=Counter(x['state'] for x in items)
    weights={'Healthy':100,'Degraded':50,'Failing':0}
    scored=[weights[x['state']] for x in items if x['state'] in weights]
    data=dict(items=items,counts=dict(counts),limit=limit,score=round(statistics.mean(scored),1) if scored else 'N/A',
              time=datetime.now(timezone.utc).isoformat(),diff={},**meta)
    timed=[e['latency']['p95'] for e in items if e['latency']]
    data['avg95']=round(statistics.mean(timed),1) if timed else '—'
    data['healthy_pct']=round(100*counts['Healthy']/len(items),1) if items else 0
    if baseline:
        prev=json.loads(baseline.read_text(encoding='utf8'))
        old={x['key']:x['state'] for x in prev['items']}
        now={x['key']:x['state'] for x in items}
        data['diff']=dict(added=sorted(now.keys()-old.keys()),removed=sorted(old.keys()-now.keys()),
            regressions=[k for k in now.keys()&old.keys() if weights.get(now[k],-1)<weights.get(old[k],-1)],previous_score=prev['score'])
    write(out/'report.json',data)
    render(out,data)

async def navigation(page)->dict:
    return await page.evaluate('''()=>{
      const n=performance.getEntriesByType("navigation")[0]
      if(!n)return {}
      const ms=x=>x>0?Math.round(x*100)/100:null
      return {first_byte:ms(n.responseStart),dom_ready:ms(n.domContentLoadedEventEnd),load:ms(n.loadEventEnd)}
    }''')

def studio(directory:Path,records:list,timing=None)->None:
    build(directory/'scout',[dict(url=x['url'],method=x['method'],template=x.get('template'),query=x['query'],status=x['status'],
        ms=x.get('duration_ms'),time=x['system_time'],delta=x.get('clock_delta_s'),case=x['case'],error='transport' if x.get('error') else None,ttfb=x.get('ttfb_ms'),size=x.get('bytes')) for x in records],navigation=timing or {})
