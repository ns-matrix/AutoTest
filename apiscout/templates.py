"""Build repeatable request examples without storing sessions or arbitrary field values."""
import json,re
from urllib.parse import parse_qsl,urlsplit,quote

SAFE_FIELDS={'page','limit','offset','pagesize','size','sort','order','direction','symbol','exchange','interval','format','locale','currency','lang','period','category','market','segment','type'}
SECRET=re.compile('pass|token|secret|auth|cookie|session|credential|key|email|phone|address|signature|bearer|account|user|contact|csrf|personal',re.I)
NAME=re.compile(r'[A-Za-z_][a-zA-Z_0-9.\[\]-]{0,55}')

def capture(req,ident):
    headers={k.lower():v for k,v in getattr(req,'headers',{}).items()}
    prefix=ident.replace('-','_')
    missing=[]
    def variable(label):
        key=f'{prefix}_{len(missing)+1}_'+re.sub('[^a-zA-Z0-9_]','_',label)[:35]
        missing.append(key)
        return '{{'+key+'}}'
    def clean(k,v,depth=0):
        if depth>8 or SECRET.search(k):return variable(k)
        if isinstance(v,dict):
            if len(v)>100 or any(not NAME.fullmatch(a) for a in v):return variable(k)
            return {a:clean(a,b,depth+1) for a,b in v.items()}
        if isinstance(v,list):
            return [clean(k,a,depth+1) for a in v] if len(v)<=50 else variable(k)
        if v is None or v=='':return v
        if k.lower()=='symbol' and not re.fullmatch('[A-Z0-9&.-]{1,20}',str(v)):return variable(k)
        if k.lower() in SAFE_FIELDS and re.fullmatch(r'[a-zA-Z0-9_. -]{1,24}',str(v)) and not re.search(r'\d{8}|[a-zA-Z0-9]{20}',str(v)):return v
        return variable(k)
    def pairs(raw):
        return [[k,clean(k,v)] for k,v in parse_qsl(raw,keep_blank_values=True,max_num_fields=150) if NAME.fullmatch(k)]
    query=pairs(urlsplit(req.url).query)
    safe={}
    media=headers.get('content-type','').split(';')[0].strip().lower()
    if re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+',media) and not media.startswith('multipart/'):safe['Content-Type']=media
    if headers.get('accept') in ('application/json','application/xml','text/plain','*/*'):safe['Accept']=headers['accept']
    if 'authorization' in headers:
        safe['Authorization']=('Bearer ' if headers['authorization'].lower().startswith('bearer ') else '')+variable('authorization')
    for key in headers:
        if key.startswith('x-') and NAME.fullmatch(key) and key not in ('x-request-id','x-correlation-id'):
            safe[key]=variable(key)
    kind='none'
    body=None
    if req.method not in ('GET','HEAD','OPTIONS'):
        try:
            raw=getattr(req,'post_data_buffer',None)
            if raw:
                if len(raw)>65536:raise ValueError()
                if media=='application/json' or media.endswith('+json'):
                    body=clean('payload',json.loads(raw))
                    kind='json'
                elif media=='application/x-www-form-urlencoded':
                    body=pairs(raw.decode())
                    kind='urlencoded'
                else:raise ValueError()
        except (ValueError,UnicodeError,RecursionError):
            kind='manual'
            body=variable('body')
    return dict(id=ident,query=query,headers=safe,kind=kind,body=body,missing=missing,
                session='cookie' in headers,write=req.method not in ('GET','HEAD','OPTIONS'))

def apply(request,template,env,case):
    for name in template['missing']:env[name]=''
    def encode(value):
        return value if value.startswith('{{') else quote(value,safe='')
    args='&'.join(quote(k,safe='')+'='+encode(str(v)) for k,v in template['query'])
    request['url']=request['url'].split('?')[0]+('?'+args if args else '')
    request['header']=[{'key':k,'value':v} for k,v in template['headers'].items()]
    kind=template['kind']
    body=template['body']
    request.pop('body',None)
    if kind=='json':
        request['body']=dict(mode='raw',raw=json.dumps(body,indent=2,ensure_ascii=False),options={'raw':{'language':'json'}})
    elif kind=='urlencoded':
        request['body']=dict(mode='urlencoded',urlencoded=[dict(key=k,value=v) for k,v in body])
    elif kind=='manual':request['body']=dict(mode='raw',raw=body)
    notes=[template['id'],case or 'No associated case']
    if template['missing']:notes.append('Required variables: '+', '.join(template['missing']))
    if template['session']:notes.append('Re-establish the session locally.')
    if template['write']:notes.append('Review side effects before sending.')
    request['description']=' · '.join(notes)
