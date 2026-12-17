"""Offline policy, clock assertions and repeatable case selection."""
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from fastapi import HTTPException

def stamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')

def permitted(url):
    if os.getenv('AUTOTEST_OFFLINE') != '1':
        return True
    hosts = {'localhost', '127.0.0.1', '::1'}
    hosts.update(x.strip().lower() for x in os.getenv('AUTOTEST_HOSTS','').split(',') if x.strip())
    p = urlsplit(url)
    return p.scheme in ('http','https','ws','wss') and p.hostname in hosts and not p.username

def check_url(url):
    if not permitted(url):
        raise HTTPException(400, 'Host outside AUTOTEST_HOSTS in offline mode')

async def guard(page):
    if os.getenv('AUTOTEST_OFFLINE') != '1':
        return
    async def route(r):
        if permitted(r.request.url):
            await r.continue_()
        else:
            await r.abort()
    await page.context.route('**/*',route)
    async def socket(ws):
        if permitted(ws.url):
            ws.connect_to_server()
        else:
            await ws.close()
    await page.context.route_web_socket('**/*',socket)

def clock(text, fmt, tolerance, offset=None, now=None):
    zone = timezone(timedelta(minutes=offset)) if offset is not None else None
    ref = (now or datetime.now().astimezone()).astimezone(zone)
    data = dict(display=text[:200], reference=ref.isoformat(), format=fmt, tolerance_s=tolerance)
    try:
        parsed = datetime.strptime(text.strip(),fmt)
        has_date = '%Y' in fmt and '%d' in fmt and any(t in fmt for t in ('%m','%b','%B'))
        has_time = ('%H' in fmt or ('%I' in fmt and '%p' in fmt)) and '%M' in fmt
        if not has_date and not has_time:
            raise ValueError
        if parsed.tzinfo:
            ref = ref.astimezone(parsed.tzinfo)
        if has_date and not has_time:
            delta = (parsed.date()-ref.date()).days
            data['delta_days'] = delta
            ok = delta == 0
        else:
            if not has_date:
                parsed = parsed.replace(year=ref.year,month=ref.month,day=ref.day)
            if '%S' not in fmt:
                ref = ref.replace(second=0)
            delta = (parsed.replace(tzinfo=ref.tzinfo)-ref.replace(microsecond=0)).total_seconds()
            if not has_date:
                delta = (delta+43200)%86400-43200
            data['delta_s'] = delta
            ok = abs(delta)<=tolerance
        return ('PASSED' if ok else 'FAILED'), f'Display minus system: {delta:+g} '+('seconds' if has_time else 'days'), data
    except ValueError:
        return 'INCONCLUSIVE','Cannot parse display with selected date/time format',data

def selection(old, scope):
    actions = old.get('workflow',[])
    if not actions or 'manual_events' in old:
        raise HTTPException(400,'No replayable plan. Manual records require reviewed steps and fresh inputs.')
    if scope == 'all':
        return actions, []
    cases = old['cases']
    if not old.get('atomic') or len(cases)!=len(actions):
        raise HTTPException(400,'Case selection requires a complete atomic recording')
    ids = [i for i,c in enumerate(cases) if (c['status']=='FAILED' if scope=='failed' else c['id']==scope)]
    if not ids:
        raise HTTPException(400,'No matching cases')
    # Restore state once through the last target. Never launch a fresh planner.
    return actions[:ids[-1]+1], [cases[i]['id'] for i in ids]

def metrics(run):
    cases = run['cases']
    counts = {s:sum(c['status']==s for c in cases) for s in ('PASSED','FAILED','SKIPPED','INCONCLUSIVE','OBSERVED')}
    n = counts['PASSED']+counts['FAILED']
    targets = run.get('targets',[])
    return dict(total=len(cases), **counts, pass_pct=round(100*counts['PASSED']/n,1) if n else None,
                target_results={c['id']:c['status'] for c in cases if c['id'] in targets})

def infer_format(value):
    """Only infer unambiguous numeric displays. Never guess day/month order."""
    import re
    for pattern,fmt in (
        (r'\d{4}-\d\d-\d\d','%Y-%m-%d'),
        (r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d','%Y-%m-%d %H:%M:%S'),
        (r'\d{1,2}:\d\d:\d\d','%H:%M:%S'),
        (r'\d{1,2}:\d\d','%H:%M'),
        (r'\d{1,2}:\d\d [AP]M','%I:%M %p'),
    ):
        if re.fullmatch(pattern,value.strip(),re.I):
            return fmt
    return None
