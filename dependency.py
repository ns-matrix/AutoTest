"""Bounded component discovery and observed state changes, not inferred causality."""
import re,json
from features import DISCOVER
SAFE=re.compile(r'^(previous|prev|next|left|right|slide (left|right)|scroll (left|right)|[←→‹›❮❯])$',re.I)
DENY=re.compile(r'delete|remove|buy|sell|pay|submit|logout|sign out|purchase|send|confirm',re.I)
async def discover(page, roots):
    if not roots:return
    script="""roots=>{
      const selected=roots.flatMap(s=>{try{return Array.from(document.querySelectorAll(s)).slice(0,10).map(e=>({e,s}))}catch{return []}})
      const scoped=selected.map(({e})=>e.matches('input,button,[role=searchbox],[role=button]')?
         e.closest('[role=search],form,.input-group,.search-box')||(e.parentElement?.matches('body,main,html')?e:e.parentElement):e)
      const items=("""+DISCOVER+""")(scoped)
      return items.flatMap(x=>{
        const e=document.querySelector(x.selector)
        const i=scoped.findIndex(n=>n?.contains(e))
        if(i<0||!e||e.matches(':disabled,[aria-disabled=true]'))return []
        const search=e.matches('input[type=search],input[type=text],input:not([type])')&&
         (e.type==='search'||x.role==='searchbox'||/search|query|quote/i.test([x.label,e.id,e.name,e.placeholder].join(' ')))
        const button=e.matches('button,[role=button],[role=tab],[role=option],a[aria-controls],a[data-toggle],a[data-bs-toggle]')
        const label=e.getAttribute('aria-label')||e.innerText.trim()||e.title||e.querySelector('img')?.alt||e.id||x.label
        return [{...x,label:label.slice(0,100),root:selected[i].s,
          search,button,submit:!!e.form&&e.type==='submit',download:e.hasAttribute('download')}]
      })
    }"""
    for item in await page.evaluate(script,roots):yield item

def candidates(items,term='test'):
    out=[];seen=set()
    for x in sorted(items,key=lambda x:0 if x.get('search') else 1 if x.get('button') else 2):
        label=x['label'].strip();sel=x['selector']
        if sel in seen or DENY.search(label):continue
        action='visible';value=''
        if x.get('search') or x.get('type')=='search':
            action='fill';value=term.strip() or 'test'
        elif not DENY.search(label+' '+sel) and not x.get('submit') and not x.get('download'):
            if x.get('button') or x.get('role') in ('tab','option') or x['tag']=='button':
                if SAFE.fullmatch(label) or x.get('role') in ('tab','option') or re.search(r'search|menu|toggle|expand|show|language|accessibility|events|filter',label+' '+sel,re.I):
                    action='click'
            elif x['tag']=='a' and x.get('href') and not x['href'].lower().startswith(('#','mailto:','tel:','javascript:')):
                action='link'
        if action=='visible' and x['tag'] not in ('button','a','input','select','textarea') and not x.get('button'):continue
        seen.add(sel)
        step=dict(action=action,selector=sel,value=value,title=action.title()+' · '+label,observe=action in ('fill','click'))
        if action=='click' and SAFE.fullmatch(label) and x.get('root'):
            step.update(title='Test '+label,evidence_selector=x['root'])
        out.append(step)
    return out[:40]

SNAPSHOT=r'''() => {let out={};let nodes=[...document.querySelectorAll('output,[class],main,section,article,form,table,canvas,svg,[role=tabpanel],[role=listbox],[role=region],[role=status],[aria-live],[id],button,[role=tab],input')];for(let e of nodes.slice(0,600)){let r=e.getBoundingClientRect();if(!r.width||!r.height||getComputedStyle(e).visibility==='hidden')continue;let a=[];for(let p=e;p&&p.nodeType===1;p=p.parentElement){if(p.id&&document.querySelectorAll('#'+CSS.escape(p.id)).length===1){a.unshift('#'+CSS.escape(p.id));break}let n=1,q=p;while(q=q.previousElementSibling)if(q.tagName===p.tagName)n++;a.unshift(p.localName+':nth-of-type('+n+')')}let s=a.join(' > ');out[s]={text:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,500),disabled:e.matches(':disabled')||e.getAttribute('aria-disabled')==='true',checked:e.checked,selected:e.getAttribute('aria-selected'),expanded:e.getAttribute('aria-expanded'),value:e.matches('input')&&e.type!=='password'?e.value.slice(0,100):'',scroll:Math.round(e.scrollLeft),x:Math.round(r.x),y:Math.round(r.y),transform:getComputedStyle(e).transform,graphic:e.matches('svg')?e.innerHTML.slice(0,1500):''}}return out}'''
def changes(a,b):
    out=[]
    for k in dict.fromkeys([*a,*b]):
        x,y=a.get(k),b.get(k)
        if x==y:continue
        fields=[f for f in ('disabled','checked','text','selected','expanded','value','scroll','transform','graphic') if (x or {}).get(f)!=(y or {}).get(f)]
        if x is None or y is None:fields.append('presence')
        if fields:out.append({'target':k,'fields':fields,'before':{f:(x or {}).get(f) for f in fields},'after':{f:(y or {}).get(f) for f in fields}})
    out.sort(key=lambda e: not set(e['fields']).intersection({'disabled','checked','presence','expanded','selected'}))
    return out[:30]
