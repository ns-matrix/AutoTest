import asyncio, time, re, json
from evidence import capture
from upgrade import contextual

# Capture trusted clicks before default action; replay only the user's selected click.
SCRIPT=r'''() => {
const selector=e=>{for(const s of [e.id?'#'+CSS.escape(e.id):'',...['data-testid','name','aria-label','placeholder'].filter(a=>e.hasAttribute(a)).map(a=>e.localName+'['+a+'='+JSON.stringify(e.getAttribute(a))+']')]){if(s&&document.querySelectorAll(s).length===1)return s}let a=[];for(let p=e;p;p=p.parentElement){let n=1,q=p;while(q=q.previousElementSibling)if(q.tagName===p.tagName)n++;a.unshift(p.localName+':nth-of-type('+n+')');if(document.querySelectorAll(a.join(' > ')).length===1)break}return a.join(' > ')};
let busy=false; const info=e=>({selector:selector(e),label:(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.localName).trim().slice(0,100),url:location.href});
let inputBefore=new WeakMap();
document.addEventListener('focusin',e=>{if(e.target.matches('input,textarea,select')){let t=e.target;inputBefore.set(t,window.qaBefore({...info(t),action:'fill',quality:'focus baseline'}).catch(()=>null))}},true);
document.addEventListener('change',async e=>{let t=e.target;if(!t.matches('input,textarea,select'))return;let id=await inputBefore.get(t);await window.qaAfter({...info(t),action:'fill',id,quality:'focus baseline',redacted:true})},true);
document.addEventListener('click',async e=>{if(!e.isTrusted||busy)return;let t=e.target.closest('button,a,input,select,textarea,[role=button],[role=tab]')||e.target;if(t.matches('input,select,textarea'))return;e.preventDefault();e.stopImmediatePropagation();busy=true;try{await window.qaClick({...info(t),action:'click',quality:'pre-action capture'})}finally{busy=false}},true);
}'''
PICKER=r'''() => {let old=null,outline='';document.addEventListener('pointerover',e=>{if(old)old.style.outline=outline;old=e.target;outline=old.style.outline;old.style.outline='3px solid #00aaff'},true);document.addEventListener('click',e=>{e.preventDefault();e.stopImmediatePropagation();let t=e.target.closest('button,a,input,select,textarea,[role=button],[role=tab]')||e.target;if(old)old.style.outline=outline;let s=t.id?'#'+CSS.escape(t.id):'';if(!s||document.querySelectorAll(s).length!==1){s='';for(let a of ['data-testid','name','aria-label','placeholder'])if(t.hasAttribute(a)){let q=t.localName+'['+a+'='+JSON.stringify(t.getAttribute(a))+']';if(document.querySelectorAll(q).length===1){s=q;break}}}if(!s){let a=[];for(let p=t;p;p=p.parentElement){let n=1,q=p;while(q=q.previousElementSibling)if(q.tagName===p.tagName)n++;a.unshift(p.localName+':nth-of-type('+n+')');if(document.querySelectorAll(a.join(' > ')).length===1)break}s=a.join(' > ')}window.qaPick({selector:s,label:(t.innerText||t.placeholder||t.localName).slice(0,100)})},true)}'''
def group(events):
    groups=[]
    for e in events:
        if not groups or len(groups[-1])>=8 or e['at']-groups[-1][-1]['at']>15 or groups[-1][-1]['url']!=e['url'] or (groups[-1][-1]['action']=='click' and e['action']=='click'):
            groups.append([])
        groups[-1].append(e)
    return groups

def observation(raw,fallback):
    try:
        x=json.loads(raw); s=x['observation']
        if not isinstance(s,str) or not 1<=len(s)<=240 or re.search(r'think|reasoning|analy[sz]e|core task|\*\*|<think>|\bpassed\b|\bfailed\b',s,re.I):return fallback
        return s
    except (ValueError,TypeError,KeyError):return fallback

async def record_session(page,cfg,run,d,api,pending,render,safe_url):
    events=[]; captures={}; lock=asyncio.Lock(); counter=0
    async def before(source,e):
        nonlocal counter
        counter+=1; key=str(counter); e.update(at=time.time(),url=safe_url(e['url']),start=len(api)); captures[key]=e
        try:
            name='manual-'+key+'-before.jpg';await capture(page,e['selector'],d/name);e['before']=name
            if cfg.contextual:
                name='manual-'+key+'-before-context.jpg';await contextual(page,e['selector'],d/name);e['before_context']=name
        except Exception: e['capture_error']='Before capture unavailable'
        return key
    async def after(source,e):
        async with lock:
            b=captures.pop(str(e.get('id')),{}); item={**b,**e,'url':safe_url(e['url']),'at':time.time()}; item.pop('id',None)
            await asyncio.sleep(.35)
            try:
                name='manual-'+str(len(events)+1)+'-after.jpg';item['ui_text']=await capture(page,e['selector'],d/name);item['after']=name
                if cfg.contextual:
                    name='manual-'+str(len(events)+1)+'-after-context.jpg';await contextual(page,e['selector'],d/name);item['after_context']=name
            except Exception: item['capture_error']='After capture unavailable'
            if pending:await asyncio.wait(list(pending),timeout=3)
            item['api']=api[b['start']:] if 'start' in b else [];events.append(item);run['done']=len(events);run['total']=len(events)
    async def click(source,e):
        if len(events)>=100:return
        key=await before(source,e)
        try:
            # DOM click avoids re-entering trusted event interception. Some sites require trusted input.
            await page.locator(e['selector']).evaluate('(e)=>e.click()',timeout=5000)
        except Exception as ex:e['error']=type(ex).__name__
        await after(source,{**e,'id':key})
    await page.expose_binding('qaBefore',before);await page.expose_binding('qaAfter',after);await page.expose_binding('qaClick',click);await page.add_init_script('('+SCRIPT+')()');await page.goto(cfg.url)
    run['current']='Manual recording — Stop to group actions'
    while not run.get('stop') and not page.is_closed():await asyncio.sleep(.25)
    async with lock:pass
    run['manual_events']=events
    for i,g in enumerate(group(events),1):
        run['cases'].append(dict(id=f'TC-M{i:03}',action='Manual workflow',selector=g[0]['selector'],title='Interact with '+g[0]['label'],ui_text=g[-1].get('ui_text',''),expected='Recorded workflow; independent assertion required',status='OBSERVED',reason='Manual actions recorded; outcome not independently verified',steps=[e['action']+' '+e['label']+(' (value redacted)' if e.get('redacted') else '') for e in g],before=g[0].get('before'),after=g[-1].get('after'),before_context=g[0].get('before_context'),after_context=g[-1].get('after_context'),api=[a for e in g for a in e['api']],evidence_steps=g))
    render(run,d)
