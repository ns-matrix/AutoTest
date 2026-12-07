import json,base64,re
from features import ask
from types import SimpleNamespace

def vision_config(cfg):
 return SimpleNamespace(base_url=cfg.vision_url or cfg.base_url,model=cfg.vision_model or cfg.model,api_key=cfg.vision_key or (cfg.api_key if not cfg.vision_url or cfg.vision_url==cfg.base_url else ''))
async def caption(cfg,d,name,phase):
 if not name or not (d/name).is_file():return 'Evidence unavailable.'
 try:
  raw=await ask(vision_config(cfg),[{'role':'user','content':[{'type':'text','text':'Describe only visible content in this '+phase+' screenshot in one short sentence. Return JSON {"observation":"..."}. Do not infer success.'},{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode((d/name).read_bytes()).decode()}}]}],400)
  from manual import observation
  return observation(raw,'Vision returned invalid caption.')
 except Exception as e:return 'Vision unavailable: '+type(e).__name__
async def contextual(page,selector,path):
 loc=page.locator(selector).first
 await loc.scroll_into_view_if_needed(timeout=3000)
 old=await loc.evaluate('(e)=>{let s=e.getAttribute("style");e.style.setProperty("outline","4px solid #ff8c00","important");return s}')
 try:await page.screenshot(path=str(path),full_page=True,type='jpeg',quality=75,timeout=8000)
 finally:await loc.evaluate('(e,s)=>s===null?e.removeAttribute("style"):e.setAttribute("style",s)',old)

def workflow_groups(cases):
 out=[]
 for c in cases:
  if out and c['action'] in ('fill','press','click') and out[-1]['action']=='fill' and (c['selector']==out[-1]['selector'] or c['action']=='click'):
   p=out[-1];p['steps']+=c['steps'];p['after']=c.get('after');p['api']+=c.get('api',[]);p['status']=c['status'] if p['status']!='FAILED' else 'FAILED';p['reason']+='; '+c['reason'];p['expected']=c['expected'];p['ui_text']=c.get('ui_text','');p['mapping']=c.get('mapping',[]);p['action']=c['action'];p['title']='Input and submit workflow'
  else:out.append(c)
 return out
