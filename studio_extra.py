from workflow import stamp, check_url
import contextvars, json, time, httpx, re
active=contextvars.ContextVar('active',default=None)
def log(role,content):
 r=active.get()
 if r is not None:r.setdefault('logs',[]).append({'role':role,'content':str(content)[:12000],'time':stamp(),'case':r.get('case_id','')})
async def chat(cfg,messages,limit=1200):
 if not cfg.base_url: raise ValueError("LLM disabled")
 check_url(cfg.base_url)
 # Do not store image payloads or credentials in logs.
 log('LLM input',json.dumps(messages,default=str) if all(isinstance(m.get('content'),str) for m in messages) else 'Multimodal request (image payload omitted)')
 try:
  async with httpx.AsyncClient(timeout=45,trust_env=False) as c:
   r=await c.post(cfg.base_url.rstrip('/')+'/chat/completions',headers={'Authorization':'Bearer '+cfg.api_key} if cfg.api_key else {},json={'model':cfg.model,'messages':messages,'max_tokens':limit,'temperature':0.1});r.raise_for_status();out=r.json()['choices'][0]['message']['content'];log('LLM output',out);return out
 except Exception as e:log('Error',type(e).__name__+(' HTTP '+str(e.response.status_code) if isinstance(e,httpx.HTTPStatusError) else ''));raise

def compare(old,new):
 def keys(cases):
  out={}; counts={}
  for c in cases:
   k=(c.get('action'),c.get('selector'));counts[k]=counts.get(k,0)+1;out[(*k,counts[k])]=c
  return out
 a,b=keys(old),keys(new);return [{'id':(b.get(k) or a[k])['id'],'previous':a.get(k,{}).get('status','NEW'),'current':b.get(k,{}).get('status','NOT RUN'),'previous_reason':a.get(k,{}).get('reason',''),'current_reason':b.get(k,{}).get('reason',''),'previous_changes':a.get(k,{}).get('dependencies',[]),'current_changes':b.get(k,{}).get('dependencies',[]),'changed':any(a.get(k,{}).get(f)!=b.get(k,{}).get(f) for f in ('status','reason','dependencies','ui_text','mapping'))} for k in dict.fromkeys([*a,*b])]
