"""Build a typed graph from rendered DOM ancestry, declared targets and QA observations."""
import json
from pathlib import Path
from anytree import Node, PreOrderIter
import networkx as nx

PROFILE="""()=>{
 if(!window.PerformanceObserver)return
 try{
  const entries=[]
  new PerformanceObserver(list=>{
   for(const t of list.getEntries())if(entries.length<100)entries.push({start:Math.round(t.startTime),ms:Math.round(t.duration)})
  }).observe({type:'longtask',buffered:true})
  window.__autoTestTasks=entries
 }catch{}
}"""
TREE=r"""selectors=>{
 const version=document.querySelector('[ng-version]')?.getAttribute('ng-version')
 const debug=typeof window.ng?.getComponent==='function'
 const rows=[], nodes=new Map(),aliases=new Map()
 for(const s of selectors.slice(0,1200)){
    try{const found=document.querySelectorAll(s);if(found.length===1){
       const e=found[0];if(!aliases.has(e))aliases.set(e,[]);aliases.get(e).push(s)
    }}catch{}
 }
 function add(e){
    if(!e||nodes.has(e)||rows.length>=1800)return
    add(e.parentElement)
    if(rows.length>=1800)return
    const parent=nodes.get(e.parentElement)
    let pos=1,p=e;while(p=p.previousElementSibling)if(p.tagName===e.tagName)pos++
    const id=e.id?'#'+CSS.escape(e.id):''
    const fallback=(parent?parent.css+' > ':'')+e.localName+':nth-of-type('+pos+')'
    const css=aliases.get(e)?.[0]||(id&&document.querySelectorAll(id).length===1?id:fallback)
    const search=e.matches('input[type=search],input[role=searchbox],input[type=text],input:not([type])') && (e.type==='search'||e.getAttribute('role')==='searchbox'||/search/i.test(e.id+' '+e.placeholder))
    const action=search?'search':e.matches('a[href]')&&/^https?:/.test(e.protocol)&&!e.getAttribute('href').startsWith('#')&&!e.hasAttribute('download')?'link':
      e.matches('button,[role=button],[role=tab],a[href^="#"]')&&!e.disabled&&!(e.form&&e.type==='submit')&&!/delete|remove|logout|sign out|purchase|submit|pay|subscribe|order|save/i.test(e.innerText+' '+e.getAttribute('aria-label')+' '+e.id)?'click':'visible'
    const row={action,css,parent:parent?.css||null,tag:e.localName,classes:[...e.classList].slice(0,12),aliases:aliases.get(e)||[],role:e.getAttribute('role')||''}
    if(debug||e.hasAttribute('ng-version')){
       const a={version,debug}
       if(debug)try{
         const c=window.ng.getComponent(e)
         if(c){
           a.component=c.constructor?.name||e.localName
           a.fields=Object.keys(c).filter(k=>!/^_|password|token|secret|cookie/i.test(k)).slice(0,40)
         }
         a.directives=(window.ng.getDirectives?.(e)||[]).map(d=>d.constructor?.name).slice(0,25)
         a.events=(window.ng.getListeners?.(e)||[]).map(x=>x.name).slice(0,30)
         if(c&&window.ng.getInjector)a.injector=window.ng.getInjector(e)?.constructor?.name
       }catch{}
       if(a.component||a.directives?.length||a.events?.length||e.hasAttribute('ng-version'))row.angular=a
    }
    nodes.set(e,row);rows.push(row)
 }
 for(const e of aliases.keys())add(e)
 if(debug||version)for(const e of document.querySelectorAll('body *')){
    if(rows.length>=1800)break
    if(e.hasAttribute('ng-version')||e.localName.includes('-')||e.matches('router-outlet,ng-component'))add(e)
    else if(debug)try{if(ng.getComponent(e)||ng.getDirectives?.(e)?.length)add(e)}catch{}
 }
 for(const e of document.querySelectorAll('main,nav,section,article,table,form,fieldset,output,button,input,select,textarea,[role],[aria-live],[id]')){
   if(rows.length>=1800)break
   if(!e.matches('script,style,meta,link'))add(e)
 }
 if(rows.length)rows[0].profile={version,debug,tasks:window.__autoTestTasks||[],paints:performance.getEntriesByType('paint').map(p=>[p.name,Math.round(p.startTime)])}
 return rows
}"""

async def snapshot(page,groups,selectors=()):
    keys=list(selectors)
    for g in groups:
        keys.append(g['selector'])
        for c in g['controls']:
            keys.append(c['selector'])
            keys.extend(x['target'] for x in c['links'])
    return await page.evaluate(TREE,list(dict.fromkeys(filter(None,keys))))

def build(rows,groups,cases):
    graph=nx.MultiDiGraph()
    root=Node('Document')
    registry={}
    alias={}
    for row in rows:
        css=row['css']
        parent=registry.get(row.get('parent'),root)
        registry[css]=Node(css,parent=parent)
        alias.update({name:css for name in row.get('aliases',[])})
        graph.add_node(css,angular=row.get('angular'),action=row.get('action','visible'),tag=row['tag'],classes=row['classes'],role=row['role'])
        if parent is not root:
            graph.add_edge(parent.name,css,kind='contains')
    def node(css):
        css=alias.get(css,css)
        if css not in graph:
            graph.add_node(css,tag='runtime',classes=[],role='')
            registry[css]=Node(css,parent=root)
        return css
    plan=[]
    for group in groups:
        for c in group['controls']:
            src=node(c['selector'])
            graph.nodes[src].update(label=c['label'],group=group['title'],control=True)
            for link in c['links']:
                dest=node(link['target'])
                graph.add_edge(src,dest,kind='declared',via=link['via'])
                plan.append(dict(source=src,target=dest,objective='Verify '+c['label']+' and its linked output',
                    steps=['Record both elements','Perform the approved action','Check the expected output and save evidence'],
                    expected='Choose a visibility, state or text assertion before execution'))
    for src,attrs in graph.nodes(data=True):
        if attrs.get('control') and not any(x['source']==src for x in plan):
            plan.append(dict(source=src,target='Discover at runtime',objective='Inspect '+attrs['label'],
                steps=['Capture the source and its current state','Review and authorize an appropriate interaction',
                       'Compare output candidates and confirm the relevant selector'],
                expected='Unasserted until an output and condition are selected'))
    executed=set()
    for case in cases:
        if not case.get('selector'):continue
        src=node(case['selector'])
        graph.nodes[src].setdefault('cases',[]).append(case['id'])
        if case['action'] not in ('visible','clock') and case['status']!='SKIPPED':
            executed.add(src)
        for item in case.get('linked_outputs',[]):
            dest=node(item['target'])
            graph.add_edge(src,dest,kind='observed' if item.get('changed') else 'unchanged',
                           case=case['id'],via=item['via'])
    for item in plan:
        src=item['source']
        item['action']=graph.nodes[src].get('action','visible')
        item['attempted']=src in executed
        if item['target']=='Discover at runtime':
            match=next(((b,d) for _,b,d in graph.out_edges(src,data=True) if d['kind']=='observed'),None)
            if match:
                target,edge=match
                item.update(target=target,objective='Review '+graph.nodes[src]['label']+' · '+edge['case'],
                    steps=['Check the output before acting on '+src,
                           'Repeat the recorded action from '+edge['case'],
                           'Compare '+target+' with its earlier state and attach both captures'],
                    expected='Observed candidate only. Confirm the expected value or state before asserting.')
    controls=[n for n,data in graph.nodes(data=True) if data.get('control')]
    nodes=[dict(css=n.name,depth=n.depth-1,**graph.nodes[n.name]) for n in PreOrderIter(root) if n is not root]
    edges=[dict(source=a,target=b,**data) for a,b,data in graph.edges(data=True)]
    functional=nx.DiGraph((x['source'],x['target']) for x in edges if x['kind'] in ('declared','observed'))
    return dict(nodes=nodes,edges=edges,plan=plan,profile=rows[0].get('profile',{}) if rows else {},
        components=[sorted(c) for c in nx.weakly_connected_components(functional)],
        summary=dict(nodes=len(nodes),controls=len(controls),attempted=len(set(controls)&executed),
        declared=sum(x['kind']=='declared' for x in edges),observed=sum(x['kind']=='observed' for x in edges)),
        cases=[{k:c.get(k) for k in ('id','title','action','selector','purpose','expected','status','reason','steps',
                    'scene','target_image','before','after','failure_image','linked_outputs','duration_ms')} for c in cases])

def html(data):
    template=Path(__file__).with_name('graph.html').read_text(encoding='utf8')
    return template.replace('/*GRAPH_DATA*/',json.dumps(data,ensure_ascii=True).replace('<',r'\u003c'))

def save(directory,rows,run):
    data=build(rows,run.get('groups',[]),run['cases'])
    run['graph_summary']=data['summary']
    (directory/'graph.json').write_text(json.dumps(data,indent=2),encoding='utf8')
    (directory/'graph.html').write_text(html(data),encoding='utf8')
