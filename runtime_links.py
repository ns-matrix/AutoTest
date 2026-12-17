"""Observe action-window changes without installing hooks on the server."""
import asyncio
from studio_extra import log
from controls import mark

WATCH=r"""source=>{
 const key=Symbol.for('autotest.runtime.links')
 window[key]?.stop()
 const text=e=>(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,400)
 const read=e=>({shown:!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden',
    text:text(e),disabled:e.matches(':disabled,[aria-disabled=true]'),selected:e.getAttribute('aria-selected')})
 const before=new WeakMap(), changed=new Set(),hits=new WeakMap()
 const refs=(source.getAttribute('aria-controls')||'').split(/\s+/)
 const group=source.closest('form,section,article,[role=search],[role=group]')
 for(const el of [...document.body.querySelectorAll('*')].slice(0,2500)){
   if(el.childElementCount<20&&!el.matches('input,textarea,script,style'))before.set(el,read(el))
 }
 const observer=new MutationObserver(records=>{
   for(const r of records){
     let e=r.target.nodeType===1?r.target:r.target.parentElement
     if(!e)continue
     const candidates=[e,...Array.from(r.addedNodes).slice(0,10)]
     for(const el of candidates){
       if(el.nodeType!==1||el===source||source.contains(el)||el.contains(source)||
          el.closest('script,style,input,textarea,[contenteditable=true]'))continue
       const target=el.closest('output,[role=listbox],[role=status],[aria-live]')||el
       if(target.contains(source))continue
       if(changed.size>=150&&!changed.has(target))changed.delete(changed.values().next().value)
       changed.add(target);hits.set(target,(hits.get(target)||0)+1)
     }
   }
 })
 observer.observe(document.body,{childList:true,subtree:true,characterData:true,attributes:true,
   attributeFilter:['disabled','hidden','aria-hidden','aria-selected','aria-disabled','class','style']})
 function selector(e){
   const parts=[]
   for(let n=e;n;n=n.parentElement){
      const id=n.id?'#'+CSS.escape(n.id):''
      if(id&&document.querySelectorAll(id).length===1){parts.unshift(id);break}
      let i=1,p=n;while(p=p.previousElementSibling)if(p.localName===n.localName)i++
      parts.unshift(n.localName+':nth-of-type('+i+')')
   }
   return parts.join(' > ')
 }
 window[key]={stop(){observer.disconnect();delete window[key]},results(){
   const output=[]
   for(const e of changed){
     if(!e.isConnected||e===source||e.contains(source))continue
     const a=before.get(e)||null,b=read(e)
     if(JSON.stringify(a)===JSON.stringify(b)||(!b.shown&&!a?.shown))continue
     const semantic=e.matches('output,[role=listbox],[role=status],[aria-live],table,ul,ol')
     output.push({target:selector(e),via:'Runtime observation',before:a,after:b,changed:true,
       classes:[...e.classList].slice(0,12),updates:hits.get(e),score:(semantic?5:0)+(e.id?2:0)+(b.text?1:0)+
        (e.id&&refs.includes(e.id)?10:0)+(group?.contains(e)?3:0)-
        (hits.get(e)>5?5:0)})
   }
   return output.sort((a,b)=>b.score-a.score).slice(0,5)
 }}
}"""

async def begin(page,selector,case,d,i):
    loc=page.locator(selector)
    await page.screenshot(path=str(d/f'{i}-scene.jpg'),timeout=3000)
    await loc.evaluate(WATCH,timeout=2500)
    case['scene']=f'{i}-scene.jpg'
    log('Function',f'Watching for outputs of {selector}')

async def finish(page,case,d,i):
    key="window[Symbol.for('autotest.runtime.links')]"
    try:
        # Do not let a ticker end the observation window before delayed results.
        await asyncio.sleep(1.65)
        results=await page.evaluate("()=>"+key+"?.results()")
    finally:
        await page.evaluate("()=>"+key+"?.stop()")
    if results is None:
        log('Function','Document changed during action. Inspect destination evidence.')
        return
    outputs=case.setdefault('linked_outputs',[])
    existing={x['target']:x for x in outputs}
    for r in results:
        if r['target'] in existing:
            x=existing[r['target']]
            x.update(after=r['after'],changed=True,observed=True)
        else:
            outputs.append(r)
    case['steps'].append(f'Observe output changes after action · {len(results)} candidates')
    for j,x in enumerate([v for v in outputs if v.get('changed') and v.get('after',{}).get('shown',v.get('after',{}).get('visible'))][:3]):
        target=x['target']
        log('Function',f'{case["selector"]} → {target} · {x["via"]}')
        try:
            name=f'{i}-output-{j}.jpg'
            await page.locator(target).screenshot(path=str(d/name),timeout=2500)
            x['image']=name
            if j==0:
                name=f'{i}-output-focus.jpg'
                await mark(page,target,d/name,case['id']+' · OUTPUT B')
                x['focus']=name
        except Exception as exc:
            log('Evidence','Output capture unavailable · '+type(exc).__name__)
    if not outputs:
        log('Function','No visible output change detected in observation window')
