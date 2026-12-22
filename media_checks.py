"""Passive browser evidence. Keep asset traffic separate from REST replays."""
from datetime import datetime
from html import escape
import json
import re
import time
from urllib.parse import urlsplit

IMAGES = """() => Array.from(document.images, e => ({
 url:e.currentSrc || e.src, complete:e.complete, width:e.naturalWidth, height:e.naturalHeight,
 selector:e.id?'#'+CSS.escape(e.id):e.localName+Array.from(e.classList,c=>'.'+CSS.escape(c)).join('')
})).filter(x=>/^https?:/.test(x.url))"""

class MediaChecks:
    def __init__(self, context, run, clean):
        self.run, self.clean = run, clean
        self.rows = []
        self.active = {}
        self.seen = set()
        context.on('request', self.start)
        context.on('response', self.response)
        context.on('requestfinished', self.finished)
        context.on('requestfailed', self.failed)

    def add(self, url, kind):
        row = dict(id=f'IMG-{len(self.rows)+1:04}', case=self.run.get('case_id',''),
                   url=self.clean(url), kind=kind, result='UNVERIFIED',
                   time=datetime.now().astimezone().isoformat(timespec='milliseconds'))
        self.rows.append(row)
        return row

    def start(self, req):
        parsed=urlsplit(req.url)
        if parsed.scheme not in ('http','https'):return
        if req.resource_type=='image' or re.search(r'\.(png|jpe?g|webp|gif|avif|svg|ico)$',parsed.path,re.I):
            self.active[req]=(self.add(req.url,'Network'),time.monotonic())

    def response(self, resp):
        if resp.request in self.active:
            row=self.active[resp.request][0]
            row.update(status=resp.status,mime=resp.headers.get('content-type','').split(';')[0].lower())

    def finished(self, req):
        if req not in self.active:return
        row,start=self.active.pop(req)
        row['ms']=round((time.monotonic()-start)*1000)
        status=row.get('status',0)
        if 200<=status<300 and status not in (204,205) and row['mime'].startswith('image/'):
            row.update(result='PASSED',detail='Transfer and image content type verified')
        elif status>=400 or status in (204,205) or (200<=status<300 and row.get('mime','').startswith('text/')):
            row.update(result='FAILED',detail='HTTP error or unexpected image content')
        else:row['detail']='Redirect, cache or unknown content type'

    def failed(self, req):
        if req not in self.active:return
        row,start=self.active.pop(req)
        row.update(ms=round((time.monotonic()-start)*1000),result='FAILED',detail=req.failure or 'Transfer failed')

    async def inspect(self,page):
        for index,img in enumerate(await page.evaluate(IMAGES)):
            state='UNVERIFIED' if not img['complete'] else 'PASSED' if img['width'] and img['height'] else 'FAILED'
            key=(index,img['url'],img['selector'],state,img['width'],img['height'])
            if key in self.seen: continue
            self.seen.add(key)
            row=self.add(img['url'],'DOM')
            row.update(result=state,detail=f"{img['selector']} · {img['width']} × {img['height']}"+
                       (' · pending or lazy' if state=='UNVERIFIED' else ' · broken image' if state=='FAILED' else ''))

    def save(self,directory):
        self.run['media']=self.rows
        (directory/'images.json').write_text(json.dumps(self.rows,indent=2),encoding='utf8')

def media_table(rows):
    if not rows:return ''
    ordered=sorted(rows,key=lambda x: {'FAILED':0,'UNVERIFIED':1}.get(x['result'],2))
    fields=['case','kind','result','status','ms','url','detail']
    cells=''.join('<tr>'+''.join('<td>'+escape(str(row.get(k,'—')))+'</td>' for k in fields)+'</tr>' for row in ordered)
    return f"""<h2 id="images">Image checks</h2>
    <p>{sum(x['result']=='FAILED' for x in rows)} failed checks out of {len(rows)}.
    Transfers and image dimensions are separate checks. DOM rows record first observation and changes.
    Case IDs indicate when evidence was collected. Pending images remain unverified.</p>
    <table><thead><tr><th>Case</th><th>Check</th><th>Result</th><th>HTTP</th><th>ms</th><th>Resource</th><th>Evidence</th></tr></thead><tbody>{cells}</tbody></table>"""
