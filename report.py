import html,json
from features import css_color
from collections import Counter
from urllib.parse import urlsplit

def e(x):return html.escape(str(x),quote=True)
from workflow import metrics
from media_checks import media_table

def overview(run):
    stats = metrics(run)
    rate = stats['pass_pct']
    cards = ''.join(f'<div><b>{stats[k]}</b><br>{k.title()}</div>' for k in
                    ('total','PASSED','FAILED','SKIPPED','INCONCLUSIVE','OBSERVED'))
    rows = []
    for c in sorted(run['cases'],key=lambda x:x['status']!='FAILED'):
        target = ' ★' if c['id'] in run.get('targets',[]) else ''
        rows.append(f'<tr><td><a href="#{e(c["id"])}">{e(c["id"])}</a>{target}</td>'
                    f'<td>{e(c["action"])} {e(c.get("selector",""))}</td>'
                    f'<td>{e(c["status"])}</td><td>{e(c["reason"][:250])}</td>'
                    f'<td>{e(c.get("duration_ms","—"))}</td></tr>')
    logs = '\n'.join(f'{x["time"]} {x.get("case","")} {x["role"]} {x["content"]}' for x in run.get('logs',[]))
    return f"""<div style="display:flex;gap:18px;flex-wrap:wrap;background:#eef4fb;padding:16px">{cards}</div>
    <p>Pass rate among decided cases ({stats['PASSED']} passed / {stats['PASSED']+stats['FAILED']} decided, {stats['total']-stats['PASSED']-stats['FAILED']} undecided) · {str(rate)+'%' if rate is not None else 'N/A'} · Wall time {e(run.get('duration_ms','…'))} ms</p>
    <p>{e(run.get('started',''))} → {e(run.get('finished','In progress'))}</p>
    <h2>Case results · failures first</h2><p>★ Replay target. Totals include setup. Step time excludes model review.</p>
    <table><tr><th>Case</th><th>Action</th><th>Verdict</th><th>Reason</th><th>ms</th></tr>{''.join(rows)}</table>
    <details><summary>System, Playwright and model timeline</summary><pre>{e(logs)}</pre></details>
    <p class="download"><a href="cases.csv">Case CSV</a> · <a href="events.json">Events</a> · <a href="plan.json">Replay plan</a> · <a href="result.json">Results</a> · <a href="/">Open Studio for replay</a></p>"""

def destination(c):
    x=c.get('destination')
    if not x: return ''
    return (f'<h3>Destination · {e(x["title"])}</h3><p>{e(x["url"])} · HTTP {e(x["http"] or "unavailable")}</p>'
            f'<a href="{e(x["image"])}"><img alt="Destination" src="{e(x["image"])}"></a><pre>{e(x["text"])}</pre>')

def coverage(run):
    cases=run['cases']
    interactions=[c for c in cases if c['action'] in ('click','search','fill','press','link') and c['status']!='SKIPPED']
    warning='No interaction tested. Navigation and visibility alone do not verify button behavior.' if not interactions and run.get('atomic') else ''
    if run.get('vision_limited'):
        warning+=' Vision rate limited (HTTP 429). Screenshots remain available for manual review.'
    return f'<p>{e(run.get("engine","Playwright"))} · {len(interactions)} interaction attempts</p><strong style="color:#9a3505">{warning}</strong>'

def numbered_steps(c):
    notes=c.get('step_notes',[])
    rows=[]
    for i,step in enumerate(c['steps']):
        note='<br><small>Model note · '+e(notes[i])+'</small>' if i<len(notes) else ''
        rows.append('<li>'+e(step)+note+'</li>')
    return ''.join(rows)

def linked(c):
    info=c.get('structure')
    if not info and not c.get('linked_outputs'): return ''
    info=info or dict(group='Runtime',label=c['selector'],links=[])
    rows=[f'<h3>{e(info["group"])} · {e(info["label"])}</h3>']
    if c.get('scene'):
        rows.append(f'<a href="{e(c["scene"])}">Viewport before interaction</a>')
    rows.append('<p>Source A · '+e(c['selector'])+' → Output B. Timing alone does not establish causality.</p>')
    for x in c.get('linked_outputs',info['links']):
        status='Observed change' if x.get('changed') else 'No change observed' if 'changed' in x else 'Declared link only'
        rows.append(f'<p>{e(x["via"])} → <code>{e(x["target"])}</code> · {status}</p>')
        if 'before' in x:
            rows.append('<pre>'+e(json.dumps(x['before'],ensure_ascii=False))+' → '+e(json.dumps(x['after'],ensure_ascii=False))+'</pre>')
        if x.get('focus'):
            rows.append(f'<a href="{e(x["focus"])}"><img src="{e(x["focus"])}" alt="Highlighted output B"></a>')
        if x.get('image'):
            rows.append(f'<a href="{e(x["image"])}"><img src="{e(x["image"])}" alt="Linked output"></a>')
    return ''.join(rows)

def proof(c):
    if not c.get('target_image'): return ''
    name=e(c['target_image'])
    return f'<figure><a href="{name}"><img src="{name}" alt="Highlighted control"></a><figcaption>{e(c["id"])} · Target before action · open full resolution</figcaption></figure>'

def render(run,d):
    accent=css_color(run.get('theme',{}).get('accent'),'#243d75');
    counts=Counter(c['status'] for c in run['cases']); sections=[]
    inventory=run.get('api_inventory') or list({a.get('id',str(a)):a for c in run['cases'] for a in c.get('api',[])}.values())
    (d/'api.json').write_text(json.dumps(inventory,indent=2),encoding='utf8')
    for c in run['cases']:
        pics=''
        for k in ('before','after','before_context','after_context'):
            if k.endswith('context') and not c.get(k):continue
            name=c.get(k)
            if k=='after' and c['action']=='link':name=(c.get('destination') or {}).get('image') or name
            valid=isinstance(name,str) and (d/name).is_file()
            pics+=f'<figure><b>{k.title()} action</b>'+ (f'<a href="{e(name)}"><img src="{e(name)}"></a><figcaption>{e(c.get(k+"_caption") or "Captured evidence; AI caption unavailable.")}</figcaption>' if valid else '<p>Evidence unavailable — not substituted.</p>')+'</figure>'
        rows=''.join('<tr>'+''.join('<td>'+e(r.get(k,''))+'</td>' for k in ('api','path','value','status'))+'</tr>' for r in c.get('mapping',[]))
        unique={}
        for a in c.get('api',[]):unique[(a.get('method'),a.get('url'),a.get('status'))]=a
        calls=''.join(f'<p><b>{e(a.get("id"))} · {e(a.get("method"))} · HTTP {e(a.get("status"))}</b><br>{e(a.get("url"))}</p><details><summary>Captured response sample</summary><pre>{e(json.dumps(a.get("json","Unavailable"),ensure_ascii=False)[:1800])}</pre></details>' for a in list(unique.values())[:8])
        edges=''.join('<li><code>'+e(c['selector'])+'</code> → <code>'+e(x['target'])+'</code><pre>'+e(json.dumps({'before':x['before'],'after':x['after']},ensure_ascii=False))+'</pre>'+ ('<img src="'+e(x['image'])+'">' if x.get('image') else '')+'</li>' for x in c.get('dependencies',[]))
        sections.append(f'<article id="{e(c['id'])}"><a href="scout/report.html?case={e(c['id'])}">Case APIs &amp; Postman</a> <a class="download" style="float:right;padding:9px;background:#076d65;color:white" target="_top" href="/?run={e(d.name)}&amp;case={e(c["id"])}">▶ Replay</a><h2>{e(c["id"])} — {e(c.get("title",c["action"].title()+" "+c.get("selector","")[:90]))}</h2><p><b>{e(c["status"])}</b> · {e(c["reason"])}</p><p>{e(c.get("origin","recorded"))} · {e(c.get("started",""))}</p><pre>{e(json.dumps(c["clock"],indent=2)) if "clock" in c else ""}</pre><p>{e(c.get("purpose",""))}</p><p>Element · {e((c.get("element") or {}).get("tag","—"))} · Classes · {e(" ".join((c.get("element") or {}).get("classes",[])) or "—")}</p><p>Selector: <code>{e(c["selector"])}</code></p><p>Expected: {e(c["expected"])}</p>{('<figure><img src="'+e(c["failure_image"])+'"><figcaption>Failure viewport</figcaption></figure>') if c.get("failure_image") else ''}{linked(c)}{proof(c)}{destination(c)}<h3>1. Steps</h3><ol>'+numbered_steps(c)+f'</ol><h3>2. Before and after evidence</h3><div class="pics">{pics}</div><p><b>Media observation:</b> {e(c.get("visual") or "Vision review not available")}</p><h3>Observed component connections</h3><p>Temporal association, not proof of causality.</p><ul>{edges}</ul><h3>3. API calls and response data</h3>{calls or "<p>No response associated with this action.</p>"}<p>Image failures during this case · {sum(r['result']=='FAILED' and r['case']==c['id'] for r in run.get('media',[]))}</p><p>Action-window association is not proof of causality. Full captured inventory in api.json.</p><h3>4. Expected versus actual</h3><table><tr><th>Expected</th><th>Actual / reason</th></tr><tr><td>{e(c["expected"])}</td><td>{e(c["reason"])}</td></tr></table><h3>API–UI comparison</h3><p>{e(c.get("ui_text","Unavailable")[:1500])}</p><table><tr><th>API</th><th>JSON path</th><th>Value</th><th>Comparison</th></tr>{rows or "<tr><td colspan=4>No verified mapping</td></tr>"}</table><h3>5. LLM test-case summary / Test case summary</h3><p>{e(c.get("ai") or c["reason"])}</p></article>')
    conclusion=run.get('conclusion') or ('Recorded outcomes: '+', '.join(f'{v} {k.lower()}' for k,v in counts.items())+'. LLM conclusion not yet available.')
    (d/'index.html').write_text(f'''<!doctype html><html><head><meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><title>QA Automation · Test report</title><style>body{{font:14px system-ui;color:#172033;background:white;max-width:1050px;margin:24px auto;padding:16px}}h1,h2,h3{{color:#172033}}h2{{border-left:4px solid {accent};padding-left:10px}}article{{border:1px solid #ccd4e0;padding:18px;margin:18px 0}}.pics{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}figure{{margin:0;min-width:0}}img{{display:block;width:auto;max-width:100%;max-height:260px;object-fit:contain}}table{{border-collapse:collapse;width:100%;table-layout:fixed}}td,th{{border:1px solid #ccd4e0;padding:7px;text-align:left}}p,li,td,pre,code{{overflow-wrap:anywhere}}pre{{white-space:pre-wrap}}@media screen{{body{{max-width:none;margin:0;padding:clamp(12px,2vw,28px);box-sizing:border-box}}.pics{{grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr))}}}}@page{{size:A4;margin:14mm}}@media print{{button,.download{{display:none}}h1,h2,h3{{color:#172033!important;break-after:avoid}}figure,tr{{break-inside:avoid}}article{{break-before:auto}} details pre{{display:block}}}}</style></head><body><a href="api.html" class="download">API tests &amp; Postman</a> · <a href="graph.html" class="download">Node graph and evidence</a> · <a href="connections.json" class="download">Observed outputs</a> · <a href="structure.json" class="download">Element groups</a> · <a href="analysis.html" class="download">Data analysis and comparison</a> · <button onclick="print()">Print / PDF</button>{('<img style="max-height:48px" src="brand.png" alt="Website branding">') if (d/'brand.png').exists() else ''}<h1>QA Automation · Test report — {e(run.get('mode'))}</h1><p>{e(run['url'])} · {e(run['status'])}</p><p><strong>{counts['PASSED']} of {len(run['cases'])} total cases passed</strong> · {len(run['cases'])-counts['PASSED']-counts['FAILED']} undecided · <a href="#images">{sum(r['result']=='FAILED' for r in run.get('media',[]))} failed image checks</a></p><div>{coverage(run)}{overview(run)}</div><p>{e(dict(counts))} · Visibility checks: {sum(c['action']=='visible' for c in run['cases'])}</p><p>{e(run.get('error',''))}</p><h2>Execution conclusion</h2><p>{e(conclusion)}</p><a class="download" href="api.json" download>Download captured API data ({len(inventory)} records)</a>{('<h2>Regression comparison</h2><p>'+e(run.get('regression_summary',''))+'</p><table><tr><th>Case</th><th>Previous</th><th>Current</th></tr>'+''.join('<tr><td>'+e(x['id'])+'</td><td>'+e(x['previous']+' '+x['previous_reason'])+'</td><td>'+e(x['current']+' '+x['current_reason'])+ ('<mark>Changed</mark><pre>'+e(json.dumps({'previous':x.get('previous_changes',[]),'current':x.get('current_changes',[])},ensure_ascii=False)[:5000])+'</pre>' if x.get('changed') else '')+'</td></tr>' for x in run.get('comparison',[]))+'</table>') if run.get('comparison') else ''}{''.join(sections)}{media_table(run.get('media',[]))}</body></html>''',encoding='utf8')
