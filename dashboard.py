"""Summaries for saved runs. Keep raw payloads and model logs out of overview responses."""
import csv,json,re
from workflow import metrics

ARTIFACTS={'Execution report':'index.html','Case CSV':'cases.csv','Analysis':'analysis.html',
           'Node graph':'graph.html','Request log':'api.html','Waterfall':'scout/report.html',
           'Postman collection':'scout/postman/collection.json','Postman environment':'scout/postman/environment.json',
           'Replay plan':'plan.json','Events':'events.json'}

def cell(value):
    text=str(value if value is not None else '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\r','\t','\n')) else text

def export_cases(directory,run):
    keys=['id','title','status','action','selector','expected','reason','duration_ms','started']
    with (directory/'cases.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(keys+['steps','evidence'])
        for c in run['cases']:
            writer.writerow([cell(c.get(k)) for k in keys]+[cell(' | '.join(map(str,c.get('steps',[])))),cell('index.html#'+c['id'])])

def overview(directory):
    run=json.loads((directory/'result.json').read_text(encoding='utf8'))
    stats=metrics(run)
    files={k:v for k,v in ARTIFACTS.items() if (directory/v).is_file() and (directory/v).stat().st_size}
    missing=[k for k in ARTIFACTS if k not in files]
    if (directory/'scout/postman.zip').is_file():files['Postman bundle']='scout/postman.zip'
    cases=[]
    for c in run['cases']:
        row={k:c.get(k) for k in ('id','status','action','title','selector','expected','reason','duration_ms','element','steps')}
        row['evidence']=[]
        names=[c.get(k) for k in ('failure_image','scene','target_image','before','after','before_context','after_context','report_image')]
        names.append((c.get('destination') or {}).get('image'))
        names.extend(x.get('focus') or x.get('image') for x in c.get('linked_outputs',[]))
        for name in dict.fromkeys(filter(None,names)):
            if re.fullmatch(r'[a-zA-Z0-9_.-]+\.(jpg|png|webp)',name) and (directory/name).is_file():
                row['evidence'].append(name)
            else:missing.append(c['id']+' screenshot')
        cases.append(row)
    api={}
    try:
        report=json.loads((directory/'scout/report.json').read_text(encoding='utf8'))
        for item in report['items']:
            for sample in item['samples']:
                case=sample.get('case')
                if case:api[case]=api.get(case,0)+1
        totals=report.get('coverage',{})
        states=report.get('counts',{})
        score=report.get('score')
    except (OSError,ValueError,KeyError,TypeError):
        missing.append('API analytics data')
        totals,states,score={},{},None
    for row in cases:row['calls']=api.get(row['id'],0)
    reasons=[]
    if run.get('status')!='completed':reasons.append('Run did not complete')
    if stats['FAILED']:reasons.append('Failed test cases')
    if not stats['total'] or stats['total']>stats['PASSED']+stats['FAILED']:reasons.append('Unverified cases')
    if not any(c['action'] not in ('navigate','visible') for c in cases):reasons.append('No functional case executed')
    if totals.get('failures') or run.get('api_summary',{}).get('FAIL'):reasons.append('HTTP or network errors')
    if states.get('Degraded'):reasons.append('Degraded endpoints')
    if run.get('api_summary',{}).get('INCOMPLETE'):reasons.append('Incomplete API requests')
    media=run.get('media',[])
    if (directory/'images.json').is_file():files['Image checks']='images.json'
    if any(x['result']=='FAILED' for x in media):reasons.append('Failed image checks')
    if missing:reasons.append('Missing artifacts')
    return dict(id=directory.name,started=run.get('started'),url=run.get('url'),status=run.get('status'),
                duration=run.get('duration_ms'),stats=stats,files=files,missing=missing,issues=reasons,
                baseline=run.get('baseline'),root=run.get('root_id'),targets=run.get('targets',[]),
                replay_scope=run.get('replay_scope'),replay_steps=run.get('replay_steps'),
                comparison=[{k:x.get(k) for k in ('id','previous','current','previous_reason','current_reason','changed')} for x in run.get('comparison',[])],
                regression_summary=run.get('regression_summary'),regression_ai_note=run.get('regression_ai_note'),media=media,graph=run.get("graph_summary",{}),cases=cases,coverage=totals,health=states,score=score,navigation=run.get('navigation') or {})
