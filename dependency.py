"""Bounded component discovery and observed state changes, not inferred causality."""
import re,json
from features import DISCOVER
SAFE=re.compile(r'^(previous|prev|next|left|right|slide (left|right)|scroll (left|right)|[←→‹›❮❯])$',re.I)
DENY=re.compile(r'delete|remove|buy|sell|pay|submit|logout|sign out|purchase|send|confirm',re.I)
async def discover(page, roots):
    items=await page.evaluate(DISCOVER)
    for root in roots:
        loc=page.locator(root)
        for i in range(min(await loc.count(),10)):
            region=loc.nth(i)
            # Resolve each root to a unique selector, including class matches.
            selector=await region.evaluate('''e=>{let a=[];for(;e&&e.nodeType===1;e=e.parentElement){let n=1,p=e;while(p=p.previousElementSibling)if(p.tagName===e.tagName)n++;a.unshift(e.localName+':nth-of-type('+n+')')}return a.join(' > ')}''')
            for x in items:
                try:
                    inside=await page.locator(x['selector']).evaluate('(e,s)=>document.querySelector(s)?.contains(e)',selector)
                except Exception:continue
                if inside:yield {**x,'root':selector}

def candidates(items):
    out=[];seen=set()
    for x in items:
        label=x['label'].strip(); sel=x['selector']; root=x.get('root','')
        if sel in seen or DENY.search(label):continue
        action=None;value=''
        if x['tag']=='a' and x.get('href') and not x['href'].startswith(('#','mailto:','tel:','javascript:')):action='link'
        elif x['tag']=='button' and x.get('type')!='submit' and SAFE.fullmatch(label):action='click'
        elif x['role'] in ('tab','option') and x.get('type')!='submit':action='click'
        elif x['tag']=='input' and (x['type']=='search' or x['role']=='searchbox'):action='fill';value='test'
        if action:
            seen.add(sel);out.append(dict(action=action,selector=sel,value=value,evidence_selector=root or sel,title='Test '+label,observe=action!='link'))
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
