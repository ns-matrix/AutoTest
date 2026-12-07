import re, json
from decimal import Decimal, InvalidOperation

def normalize(v):
    return ' '.join(str(v).casefold().split())

def matches(value,text):
    if value is None or isinstance(value,bool):return False
    if isinstance(value,(int,float)):
        try:
            return any(Decimal(x.replace(',',''))==Decimal(str(value)) for x in re.findall(r'(?<![\w.])[+-]?\d[\d,]*(?:\.\d+)?(?![\w.])',text))
        except InvalidOperation:return False
    s=normalize(value)
    return len(s)>=3 and bool(re.search(r'(?<!\w)'+re.escape(s)+r'(?!\w)',normalize(text)))

def leaves(obj,path='$'):
    if isinstance(obj,dict):
        for k,v in obj.items():yield from leaves(v,path+'.'+k)
    elif isinstance(obj,list):
        for i,v in enumerate(obj):yield from leaves(v,f'{path}[{i}]')
    elif obj is not None and obj!='[REDACTED]':yield path,obj

def correlate(records,text,endpoint='',fields=()):
    rows=[]
    for a in records:
        if endpoint and endpoint not in a['url']:continue
        for path,v in leaves(a.get('json')):
            if fields and path not in fields:continue
            if not fields and not matches(v,text):continue
            rows.append(dict(api=a.get('id',''),path=path,value=v,status='MATCH' if matches(v,text) else 'NOT FOUND'))
    return rows[:200]
