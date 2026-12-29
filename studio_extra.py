from itertools import count
from collections import deque
from threading import Lock
from workflow import stamp, check_url
import contextvars, json, time, httpx, re
active=contextvars.ContextVar('active',default=None)
sequence=count(1)
timeline=deque(maxlen=1500)
timeline_lock=Lock()

def recent_events():
    with timeline_lock:
        return list(timeline)

def log(role,content):
    r=active.get()
    value=str(content)
    value=re.sub(r'(?i)bearer\s+[a-z0-9._~-]+','Bearer [redacted]',value)
    value=re.sub(r'(?i)("?(?:password|api_key|access_token|secret)"?\s*[:=]\s*")[^"]*',r'\1[redacted]',value)
    event=dict(role=role,content=value[:12000]+(' … [truncated]' if len(value)>12000 else ''),
               time=stamp(),case=(r or {}).get('case_id',''),replay=bool((r or {}).get('baseline')))
    if r is not None:
        r.setdefault('logs',[]).append(event)
    with timeline_lock:
        timeline.append(dict(event,seq=next(sequence),run=(r or {}).get('run_id','Studio')))

def clean_reply(raw):
 if not isinstance(raw,str): raise ValueError('Empty model output')
 text=re.sub(r'<think>.*?</think>','',raw,flags=re.I|re.S).strip()
 text=re.sub(r'^```(?:json)?\s*|\s*```$','',text,flags=re.I)
 if text.startswith(('{','[')):
  try: return json.dumps(json.loads(text),ensure_ascii=False)
  except ValueError: pass
 # Only accept a complete final JSON value after commentary.
 for match in reversed(list(re.finditer(r'(?m)^\s*(?=[{\[])',text))[-30:]):
  try: return json.dumps(json.loads(text[match.end():]),ensure_ascii=False)
  except ValueError: pass
 if re.search(r'thinking process|<think>|chain of thought',text,re.I):
  raise ValueError('Model did not supply a final answer')
 return text

async def chat(cfg,messages,limit=1200):
 run=active.get()
 vision=any(isinstance(m.get('content'),list) for m in messages)
 if vision and run is not None and run.get('vision_limited'):
  raise RuntimeError('Vision paused after HTTP 429')
 if not cfg.base_url: raise ValueError("LLM disabled")
 check_url(cfg.base_url)
 # Do not store image payloads or credentials in logs.
 safe=[]
 for m in messages:
  content=m.get('content')
  if isinstance(content,list):
   content=' '.join(str(part.get('text','[image omitted]')) for part in content if isinstance(part,dict))
  safe.append(dict(role=m.get('role','message'),content=content))
 log('Model',cfg.model)
 log('LLM input',json.dumps(safe,ensure_ascii=False,default=str))
 try:
  async with httpx.AsyncClient(timeout=45,trust_env=False) as c:
   r=await c.post(cfg.base_url.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+cfg.api_key} if cfg.api_key else {},json={'model':cfg.model,'messages':messages,'max_tokens':limit,'temperature':0.1});r.raise_for_status();out=r.json()['choices'][0]['message']['content'];out=clean_reply(out);log('LLM output',out);return out
 except Exception as e:
  if vision and run is not None and isinstance(e,httpx.HTTPStatusError) and e.response.status_code==429:
   run['vision_limited']=True
   log('Vision','HTTP 429 rate limit. Remaining vision requests paused for this run.')
  log('LLM error',type(e).__name__+(' HTTP '+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else ''));raise

def compare(old,new):
 def keys(cases):
  out={}; counts={}
  for c in cases:
   k=(c.get('action'),c.get('selector'));counts[k]=counts.get(k,0)+1;out[(*k,counts[k])]=c
  return out
 a,b=keys(old),keys(new);return [{'id':(b.get(k) or a[k])['id'],'previous':a.get(k,{}).get('status','NEW'),'current':b.get(k,{}).get('status','NOT RUN'),'previous_reason':a.get(k,{}).get('reason',''),'current_reason':b.get(k,{}).get('reason',''),'previous_changes':a.get(k,{}).get('dependencies',[]),'current_changes':b.get(k,{}).get('dependencies',[]),'changed':any(a.get(k,{}).get(f)!=b.get(k,{}).get(f) for f in ('status','reason','dependencies','ui_text','mapping'))} for k in dict.fromkeys([*a,*b])]
