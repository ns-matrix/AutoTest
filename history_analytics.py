"""Compare saved local QA runs without executing sites or exposing raw data to a model."""
from collections import Counter
import json
import re
from pathlib import Path

STATES=('PASSED','FAILED','SKIPPED','INCONCLUSIVE','OBSERVED')
RUN_ID=re.compile(r'[a-f0-9]{12}\Z')

def number(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) else None

def difference(old,new):
    return round(new-old,2) if number(old) is not None and number(new) is not None else None

def load_report(root,rid):
    if not isinstance(rid,str) or not RUN_ID.fullmatch(rid):
        raise ValueError('Invalid saved run ID')
    try:
        directory=(Path(root)/rid).resolve()
        if directory.parent!=Path(root).resolve():raise ValueError('Invalid report directory')
        run=json.loads((directory/'result.json').read_text(encoding='utf8'))
        if not isinstance(run.get('cases'),list) or not isinstance(run.get('url'),str):
            raise ValueError('Invalid report')
        return run,directory
    except (OSError,ValueError,TypeError,AttributeError) as exc:
        raise ValueError('Saved report unavailable: '+rid) from exc

def summarize(rid,run,directory):
    counts={s:sum(c.get('status')==s for c in run['cases']) for s in STATES}
    decided=counts['PASSED']+counts['FAILED']
    coverage={}
    try:
        coverage=json.loads((directory/'scout'/'report.json').read_text(encoding='utf8')).get('coverage') or {}
    except (OSError,ValueError,TypeError,AttributeError):pass
    media=run.get('media')
    return dict(id=rid,started=run.get('started'),status=run.get('status'),baseline=run.get('baseline'),
                total=len(run['cases']),**counts,undecided=len(run['cases'])-decided,
                pass_pct=round(100*counts['PASSED']/decided,1) if decided else None,
                duration_ms=number(run.get('duration_ms')),load_ms=number((run.get('navigation') or {}).get('load')),
                api_requests=number(coverage.get('requests')),api_errors=number(coverage.get('failures')),
                image_checks=len(media) if isinstance(media,list) else None,
                image_errors=sum(x.get('result')=='FAILED' for x in media) if isinstance(media,list) else None)

def case_index(cases):
    counts=Counter();result={}
    for c in cases:
        # Same observed action, selector and assertion; preserve repeated occurrences.
        # Inputs may have been intentionally omitted, so matching cannot prove identical inputs.
        signature=tuple(str(c.get(k) or '') for k in ('action','selector','expected'))
        counts[signature]+=1
        result[(*signature,counts[signature])]=c
    return result

def record_delta(a,b):
    if not isinstance(a,dict) or not isinstance(b,dict) or not isinstance(a.get('rows'),list) or not isinstance(b.get('rows'),list):
        return {'state':'Missing observation'}
    if (a.get('selector'),a.get('kind'))!=(b.get('selector'),b.get('kind')):
        return {'state':'Different regions'}
    ar,br=[str(x) for x in a['rows']],[str(x) for x in b['rows']]
    old,new=Counter(ar),Counter(br)
    changed=ar!=br or a.get('count')!=b.get('count') or a.get('headers')!=b.get('headers')
    return dict(state='Changed' if changed else 'No observed change',old_count=number(a.get('count')),
                new_count=number(b.get('count')),added=sum((new-old).values()),removed=sum((old-new).values()),
                limited=bool(a.get('truncated') or b.get('truncated')))

def compare_pair(previous,current):
    old,new=case_index(previous['cases']),case_index(current['cases'])
    rows=[];counts=Counter()
    for key in dict.fromkeys([*old,*new]):
        a,b=old.get(key),new.get(key)
        os=a.get('status','UNKNOWN') if a else 'NOT RUN'
        ns=b.get('status','UNKNOWN') if b else 'NOT RUN'
        evidence=record_delta((a or {}).get('data'),(b or {}).get('data'))
        reason_changed=bool(a and b and a.get('reason')!=b.get('reason'))
        if a and b:counts['matched']+=1
        if evidence['state']=='Changed':counts['evidence_changed']+=1
        if reason_changed:counts['reason_changed']+=1
        if not a:kind='added'
        elif not b:kind='not_run'
        elif os=='PASSED' and ns=='FAILED':kind='regression'
        elif os=='FAILED' and ns=='PASSED':kind='fixed'
        elif os!=ns:kind='verdict_changed'
        elif evidence['state']=='Changed':kind='data_changed'
        elif reason_changed:kind='reason_only'
        else:kind='unchanged'
        counts[kind]+=1
        # Include unchanged rows so exports can audit all alignment decisions.
        rows.append(dict(previous_id=(a or {}).get('id'),current_id=(b or {}).get('id'),action=key[0],selector=key[1],
                         previous=os,current=ns,kind=kind,evidence=evidence,reason_changed=reason_changed,
                         previous_reason=str((a or {}).get('reason') or '')[:500],
                         current_reason=str((b or {}).get('reason') or '')[:500],
                         duration_delta_ms=difference((a or {}).get('duration_ms'),(b or {}).get('duration_ms'))))
    order={'regression':0,'fixed':1,'verdict_changed':2,'not_run':3,'added':4,'data_changed':5,'reason_only':6,'unchanged':7}
    return {'counts':{k:counts[k] for k in ('matched','regression','fixed','verdict_changed','added','not_run','evidence_changed','reason_changed','unchanged')},
            'rows':sorted(rows,key=lambda x:order[x['kind']])}

def compare_history(root,ids,baseline):
    if not 2<=len(ids)<=8 or len(set(ids))!=len(ids) or baseline not in ids:
        raise ValueError('Select 2–8 different saved runs and choose one as the baseline')
    reports={rid:load_report(root,rid) for rid in ids}
    base=reports[baseline][0]
    if any(run['url']!=base['url'] for run,_ in reports.values()):
        raise ValueError('Select saved runs of the same recorded website URL')
    summaries={rid:summarize(rid,*value) for rid,value in reports.items()}
    ordered=sorted(ids,key=lambda rid:str(summaries[rid]['started'] or ''))
    pairs=[]
    for rid in ordered:
        if rid==baseline:continue
        pair=compare_pair(base,reports[rid][0])
        a,b=summaries[baseline],summaries[rid]
        pair.update(baseline=baseline,run_id=rid,delta={k:difference(a[k],b[k]) for k in
                    ('total','pass_pct','FAILED','undecided','duration_ms','load_ms','api_errors','image_errors')})
        pairs.append(pair)
    return dict(url=base['url'],baseline=baseline,runs=[summaries[r] for r in ordered],comparisons=pairs,
                notes=['Matched by action, selector, recorded assertion and occurrence. Omitted values cannot be compared.',
                       'Pass rate uses only passed and failed cases. Added/not-run cases are not regressions.',
                       'Data changes use saved samples; missing observations are unknown. Runtime and page timing vary by environment.'])

def ai_facts(result):
    # No URLs, selectors, raw reasons, model logs, screenshots, expected texts or input values are transmitted.
    remaining=80
    pairs=[]
    for pair in result['comparisons']:
        changed=[r for r in pair['rows'] if r['kind']!='unchanged']
        items=changed[:min(remaining,25)]
        remaining-=len(items)
        pairs.append(dict(run_id=pair['run_id'],counts=pair['counts'],delta=pair['delta'],
                          changes=[{k:r[k] for k in ('previous_id','current_id','previous','current','kind','duration_delta_ms')} for r in items],
                          omitted_changes=len(changed)-len(items)))
    return dict(baseline=result['baseline'],runs=result['runs'],comparisons=pairs,notes=result['notes'])
