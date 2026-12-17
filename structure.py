"""Semantic grouping of a rendered document. Markup indicates intent only."""
import asyncio
from collections import defaultdict
from bs4 import BeautifulSoup
from soupsieve import escape
from studio_extra import log

GROUPS = {'form','section','fieldset','nav','article','dialog','header','footer','main'}
ROLES = {'group','tablist','toolbar','navigation','dialog','search','region','radiogroup'}
WIDGETS = {'carousel','slider','swiper','slick-slider','owl-carousel','accordion','tabs','card','modal'}

def parse(html, items):
    soup=BeautifulSoup(html,'html.parser')
    ids=defaultdict(list)
    labels=defaultdict(list)
    outputs=defaultdict(list)
    for node in soup.find_all(True):
        if node.get('id'):
            ids[node['id']].append(node)
        if node.name=='label' and node.get('for'):
            labels[node['for']].append(node)
        if node.name=='output':
            for key in node.get_attribute_list('for',[]):
                outputs[key].append(node)
        if node.get('role')=='tabpanel':
            for key in node.get('aria-labelledby','').split():
                outputs[key].append(node)

    def unique(key):
        return ids[key][0] if key and len(ids[key])==1 else None

    def path(node):
        parts=[]
        while node and node.name!='[document]':
            if unique(node.get('id')) is node:
                parts.append('#'+escape(node['id']))
                break
            index=1+sum(1 for _ in node.find_previous_siblings(node.name))
            parts.append(f'{node.name}:nth-of-type({index})')
            node=node.parent
        return ' > '.join(reversed(parts))

    groups={}
    for item in items[:300]:
        sel=item['selector']
        try:
            node=unique(sel[1:]) if sel.startswith('#') else None
            if node is None:
                matches=soup.select(sel,limit=2)
                if len(matches)!=1:
                    continue
                node=matches[0]
        except (ValueError,SyntaxError):
            continue
        owner=unique(node.get('form'))
        if owner is None or owner.name!='form':
            owner=next((p for p in node.parents if p.name in GROUPS or p.get('role') in ROLES
                        or WIDGETS.intersection(p.get('class',[])) or p.get('aria-roledescription')=='carousel'),None)
        owner=owner or soup.body or soup
        group=path(owner) or 'body'
        if group not in groups:
            heading=owner.find(['legend','h1','h2','h3','h4'])
            title=owner.get('aria-label') or (heading.get_text(' ',strip=True) if heading else '') or owner.get('id') or owner.get('role') or owner.name
            groups[group]=dict(selector=group,title=title[:90],controls=[])
        links=[]
        def add(target,via):
            if target is not None and target is not node and len(links)<12:
                css=path(target)
                if not any(x['target']==css for x in links):
                    links.append(dict(target=css,via=via))
        for attr in ('aria-controls','aria-owns','list','aria-details'):
            for ref in node.get(attr,'').split():
                add(unique(ref),attr)
        for attr in ('data-bs-target','data-target','href'):
            ref=node.get(attr,'')
            if ref.startswith('#'):
                add(unique(ref[1:]),attr)
        key=node.get('id')
        if unique(key) is node:
            for target in outputs[key]:
                add(target,'output for' if target.name=='output' else 'tabpanel labelledby')
        label=node.get('aria-label')
        if not label:
            label=' '.join(t.get_text(' ',strip=True) for ref in node.get('aria-labelledby','').split() if (t:=unique(ref)) is not None)
        if not label and unique(key) is node and labels[key]:
            label=labels[key][0].get_text(' ',strip=True)
        if not label and node.find_parent('label'):
            label=node.find_parent('label').get_text(' ',strip=True)
        groups[group]['controls'].append(dict(selector=sel,tag=node.name,classes=list(node.get('class',[])),parent=path(node.parent),label=(label or item.get('label') or node.name)[:100],links=links))
    return list(groups.values())

def index(groups):
    return {c['selector']:dict(c,group=g['title'],container=g['selector'])
            for g in groups for c in g['controls']}

async def scan(page,items):
    try:
        html=await page.content()
        if len(html)>4000000:
            raise ValueError('Large document')
        groups=await asyncio.to_thread(parse,html,items)
        lookup=index(groups)
        for item in items:
            if item['selector'] in lookup:
                info=lookup[item['selector']]
                item.update(group=info['group'],links=info['links'])
        return groups
    except Exception as exc:
        log('Structure','Using browser discovery only · '+type(exc).__name__)
        return []

async def sample(page,links):
    return await page.evaluate("""links=>links.map(({target})=>{
      try{
        const nodes=document.querySelectorAll(target)
        if(nodes.length!==1)return {matches:nodes.length}
        const e=nodes[0],visible=!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'
        return {visible,disabled:e.matches(':disabled,[aria-disabled=true]'),expanded:e.getAttribute('aria-expanded'),
           text:visible?(e.innerText||'').trim().slice(0,300):''}
      }catch{return {unavailable:true}}
    })""",links)

async def measure(page,case,before,d,i):
    links=case['structure']['links']
    after=await sample(page,links)
    case['linked_outputs']=[]
    for n,(link,a,b) in enumerate(zip(links,before,after)):
        record=dict(link,before=a,after=b,changed=a!=b)
        case['linked_outputs'].append(record)
        if a!=b and b.get('visible') and n<3:
            name=f'{i}-linked-{n}.jpg'
            try:
                await page.locator(link['target']).screenshot(path=str(d/name),timeout=2000)
                record['image']=name
            except Exception:
                log('Evidence','Linked output screenshot unavailable')
