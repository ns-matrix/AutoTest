"""Check real browser requests. Never resend a captured request."""
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit,parse_qsl,quote
from html import escape
from collections import Counter
import json,time,re

def stamp():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')

class Audit:
    def __init__(self,context,run,records,clean):
        self.live={}
        self.rows=records
        self.run=run
        self.clean=clean
        context.on('request',self.start)
        context.on('requestfailed',self.failed)
        context.on('requestfinished',self.finished)

    def start(self,req):
        if req.resource_type not in ('xhr','fetch'):return
        parsed=urlsplit(req.url)
        if parsed.scheme not in ('http','https'):return
        url=self.clean(req.url)
        path=re.sub(r'(?i)(/(?:token|password|secret|session|reset|key)/)[^/]+',r'\1REDACTED',parsed.path)
        path=re.sub(r'/[A-Za-z0-9_.=-]{28,}(?=/|$)','/REDACTED',path)
        url=urlsplit(url)._replace(path=path).geturl()
        row=dict(id=f'API-{len(self.rows)+1:04}',case=self.run.get('case_id',''),url=url,
                 method=req.method,at=time.time(),system_time=stamp(),status=None,result='PENDING',
                 query=[k for k,v in parse_qsl(parsed.query,keep_blank_values=True) if re.fullmatch(r'[\w.\[\]-]{1,60}',k)])
        row['request_headers']={k:'' for k in getattr(req,'headers',{}) if k.lower() not in
            ('authorization','cookie','host','content-length','referer','origin','user-agent','proxy-authorization')
            and not k.startswith('sec-')}
        from apiscout.templates import capture
        try:row['template']=capture(req,row['id'])
        except Exception:row['template_error']='Manual review required'
        self.rows.append(row)
        self.live[req]=(row,time.monotonic())

    def response(self,resp):
        if resp.request not in self.live:return
        row,start=self.live[resp.request]
        row["ttfb_ms"]=round((time.monotonic()-start)*1000,2)
        row.update(status=resp.status,server_date=resp.headers.get('date',''),received=stamp())
        try:
            server=parsedate_to_datetime(row['server_date'])
            if server.tzinfo:row['clock_delta_s']=round(datetime.fromisoformat(row['received']).timestamp()-server.timestamp(),3)
        except (ValueError,TypeError,OverflowError):pass
        return row

    def finished(self,req):
        if req not in self.live:return
        row,start=self.live.pop(req)
        timing=getattr(req,'timing',{})
        if timing.get('responseStart',-1)>=0:row['ttfb_ms']=round(timing['responseStart'],2)
        status=row['status'] or 0
        row.update(duration_ms=round(timing['responseEnd'] if timing.get('responseEnd',-1)>=0 else (time.monotonic()-start)*1000,2),
                   result='PASS' if 200<=status<300 or status==304 else 'REDIRECT' if 300<=status<400 else 'FAIL')

    def failed(self,req):
        if req in self.live:
            row=self.live[req][0]
            self.finished(req)
            row.update(result="FAIL",error=req.failure or "Network failure")

    def save(self,d):
        for row,_ in self.live.values():row['result']='INCOMPLETE'
        rows=[{k:v for k,v in r.items() if k!='json'} for r in self.rows]
        counts=dict(Counter(x['result'] for x in rows))
        self.run['api_summary']=counts
        (d/'api_checks.json').write_text(json.dumps(dict(summary=counts,requests=rows),indent=2),encoding='utf8')
        collection={'info':{'name':'QA Automation '+d.name,'schema':'https://schema.getpostman.com/json/collection/v2.1.0/collection.json'},
                    'item':[],'variable':[]}
        seen=set()
        for x in rows:
            method,url=x['method'],x['url']
            key=(method,url,tuple(x['query']))
            if key in seen:continue
            seen.add(key)
            args=[]
            for i,k in enumerate(x['query']):
                var=x['id']+'_'+str(i)
                args.append(quote(k,safe='')+'={{'+var+'}}')
                collection['variable'].append(dict(key=var,value='',type='string'))
            request=dict(method=method,url=url+('?'+'&'.join(args) if args else ''),header=[],
                         description='Supply your own auth and query variables. Review before sending.')
            if method in ('POST','PATCH','PUT'):
                var=x['id']+'_body'
                collection['variable'].append(dict(key=var,value='',type='string'))
                request['body']=dict(mode='raw',raw='{{'+var+'}}')
            collection['item'].append(dict(name=method+' '+urlsplit(url).path,request=request,
                event=[dict(listen='test',script=dict(type='text/javascript',exec=[
                'pm.test("HTTP success or cached", () => pm.expect(pm.response.code === 304 || (pm.response.code >= 200 && pm.response.code < 300)).to.be.true)',
                'console.log(new Date().toISOString(), pm.response.responseTime, pm.response.headers.get("Date"))']))]))
        (d/'postman_collection.json').write_text(json.dumps(collection,indent=2),encoding='utf8')
        cols='id case method url status result duration_ms ttfb_ms system_time server_date clock_delta_s'.split()
        body=''.join(('<tr style="background:#ffe3e4;color:#8b1526">' if r['result']=='FAIL' else '<tr>')+''.join('<td>'+escape(str(r.get(k) if r.get(k)!=None else '—'))+'</td>' for k in cols)+'</tr>' for r in rows)
        (d/'api.html').write_text("""<!doctype html><meta charset=utf-8><title>API tests</title>
<style>body{font:15px system-ui;margin:3%;color:#143450}a{color:teal}table{border-collapse:collapse;font-size:13px}td,th{padding:10px;border-bottom:1px solid #ddd;overflow-wrap:anywhere;min-width:70px}th{background:#163652;color:white}tr:nth-child(even){background:#eff5fa}</style>
<a href="index.html">Execution report</a> · <a href="index.html#images">Image endpoints &amp; previews</a> · <a download href="scout/postman.zip">Download Postman bundle</a> · <a href="api_checks.json">JSON</a>
<a href="/client?run="""+escape(d.name)+"""">Review in REST client</a> · <a href="scout/report.html">Filter failures · Case analytics · Postman scripts</a><h1>API tests · Browser traffic</h1><b>"""+str(len(rows))+' requests · '+str(len(seen))+' templates · '+escape(str(counts))+"""</b>
<p>XHR and fetch only. PASS means HTTP 2xx or 304. Redirects are separate. Case identifies request start. Clock delta is runner receipt minus HTTP Date in seconds, including transit and possible caching. Missing dates are unverified.</p>
<p>Restore query values, credentials, headers and bodies before using Postman. Review write requests first.</p>
<table><tr>"""+''.join('<th>'+k.replace('_',' ')+'</th>' for k in cols)+'</tr>'+body+'</table>',encoding='utf8')
