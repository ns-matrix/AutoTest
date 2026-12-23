"""Passive browser evidence. Keep asset traffic separate from REST replays."""
from datetime import datetime
from html import escape
import json
import re
import time
from urllib.parse import urlsplit

IMAGES = """() => Array.from(document.images, e => ({
 rect:e.getBoundingClientRect().toJSON(),visible:getComputedStyle(e).visibility==='visible',
 url:e.currentSrc || e.src, complete:e.complete, width:e.naturalWidth, height:e.naturalHeight,
 selector:e.id?'#'+CSS.escape(e.id):e.localName+Array.from(e.classList,c=>'.'+CSS.escape(c)).join('')
})).filter(x=>/^https?:/.test(x.url))"""

import asyncio
import base64

IMAGE_TYPES={'image/jpeg','image/png','image/webp','image/gif','image/avif','image/svg+xml','image/bmp','image/x-icon'}
THUMBNAIL="""async source=>{
 const img=new Image();img.src=source
 await img.decode()
 const w=img.naturalWidth,h=img.naturalHeight
 if(!w||!h||w*h>24000000)return ''
 const scale=Math.min(1,480/w,320/h),canvas=document.createElement('canvas')
 canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale))
 canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height)
 return canvas.toDataURL('image/webp',0.85).split(',')[1]
}"""

class PreviewStore:
    """Rasterize captured bytes in an isolated offline page, never reload a URL."""
    def __init__(self,directory):
        self.directory=directory
        self.tasks=set()
        self.slots=asyncio.Semaphore(3)
        self.page=None
        self.context=None
        self.files={}
        self.crops=0
        self.used=0

    async def open(self,browser):
        self.context=await browser.new_context(offline=True,service_workers='block')
        self.page=await self.context.new_page()

    def queue(self,response,row):
        if not self.page or len(self.tasks)>=256:return
        task=asyncio.create_task(self.store(response,row))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def store(self,response,row):
        import hashlib
        try:
            async with self.slots:
                if self.used>=24*1024*1024 or len(self.files)>=500:return
                async with asyncio.timeout(8):
                    sizes=await response.request.sizes()
                    if not 0<sizes['responseBodySize']<=4194304:return
                    body=await response.body()
                    if not 0<len(body)<=4194304:return
                    digest=hashlib.sha256(body).hexdigest()
                    if digest not in self.files:
                        source='data:'+row['mime']+';base64,'+base64.b64encode(body).decode()
                        encoded=await self.page.evaluate(THUMBNAIL,source)
                        if not encoded:return
                        if digest not in self.files:
                            binary=base64.b64decode(encoded)
                            if self.used+len(binary)>24*1024*1024 or len(self.files)>=500:return
                            name='preview-'+digest+'.webp'
                            (self.directory/name).write_bytes(binary)
                            self.files[digest]=name
                            self.used+=len(binary)
                    row['preview']=self.files[digest]
        except Exception:
            row['preview_note']='Response unavailable or image could not be decoded'

    async def close(self):
        if self.tasks:
            _,pending=await asyncio.wait(list(self.tasks),timeout=10)
            for task in pending:task.cancel()
            await asyncio.gather(*pending,return_exceptions=True)
        if self.context:await self.context.close()

class MediaChecks:
    def __init__(self, context, run, clean):
        self.run, self.clean = run, clean
        self.rows = []
        self.previews=None
        self.responses={}
        self.by_url={}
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
        if (resp.request not in self.active and resp.request.resource_type in ('xhr','fetch')
                and resp.headers.get('content-type','').lower().startswith('image/')):
            self.active[resp.request]=(self.add(resp.request.url,'Network'),time.monotonic())
            self.active[resp.request][0]['timing']='From response headers'
        if resp.request in self.active:
            row=self.active[resp.request][0]
            self.responses[resp.request]=resp
            row.update(status=resp.status,mime=resp.headers.get('content-type','').split(';')[0].lower())

    def finished(self, req):
        if req not in self.active:return
        row,start=self.active.pop(req)
        row['ms']=round((time.monotonic()-start)*1000)
        response=self.responses.pop(req,None)
        status=row.get('status',0)
        if 200<=status<300 and status not in (204,205) and row['mime'].startswith('image/'):
            row.update(result='PASSED',detail='Transfer and image content type verified')
            if self.previews and response and row['mime'] in IMAGE_TYPES:
                self.by_url[req.url]=row
                self.previews.queue(response,row)
        elif status>=400 or status in (204,205) or (200<=status<300 and row.get('mime','').startswith('text/')):
            row.update(result='FAILED',detail='HTTP error or unexpected image content')
        else:row['detail']='Redirect, cache or unknown content type'

    def failed(self, req):
        self.responses.pop(req,None)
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
            if state=='FAILED' and img['visible'] and self.previews and self.previews.crops<50:
                rect=img['rect']
                viewport=page.viewport_size or {}
                x=max(0,rect['left'])
                y=max(0,rect['top'])
                w=min(480,min(viewport.get('width',0),rect['right'])-x)
                h=min(320,min(viewport.get('height',0),rect['bottom'])-y)
                if w>=8 and h>=8:
                    self.previews.crops+=1
                    name='broken-'+row['id']+'.jpg'
                    try:
                        await page.screenshot(path=str(self.previews.directory/name),clip=dict(x=x,y=y,width=w,height=h),
                                              scale='css',quality=75,timeout=1500)
                        row['broken_crop']=name
                    except Exception:
                        row['preview_note']='Broken element area unavailable'
            if state=='PASSED' and img['url'] in self.by_url:
                row['source_id']=self.by_url[img['url']]['id']
            row.update(result=state,detail=f"{img['selector']} · {img['width']} × {img['height']}"+
                       (' · pending or lazy' if state=='UNVERIFIED' else ' · broken image' if state=='FAILED' else ''))

    def save(self,directory):
        files={r['id']:r['preview'] for r in self.rows if r.get('preview')}
        for r in self.rows:
            if r.get('source_id') in files:r['preview']=files[r['source_id']]
        self.run['media']=self.rows
        (directory/'images.json').write_text(json.dumps(self.rows,indent=2),encoding='utf8')

def media_table(rows):
    if not rows:return ''
    ordered=sorted(rows,key=lambda x: {'FAILED':0,'UNVERIFIED':1}.get(x['result'],2))
    fields=['case','kind','result','status','ms','url','detail']
    def proof(row):
        name=row.get('preview','')
        if re.fullmatch(r'preview-[a-f0-9]{64}\.webp',name):
            return f'<a href="{name}"><img src="{name}" alt="Captured thumbnail"></a>'
        crop=row.get('broken_crop','')
        if re.fullmatch(r'broken-IMG-[0-9]+[.]jpg',crop):
            return f'<a href="{crop}"><img src="{crop}" alt="Broken image location">Page crop · failed</a>'
        return 'No capture'
    cells=''.join('<tr>'+''.join('<td>'+escape(str(row.get(k,'—')))+'</td>' for k in fields)+'<td>'+proof(row)+'</td></tr>' for row in ordered)
    return f"""<h2 id="images">Image checks</h2>
    <p>{len(set(x['url'] for x in rows if x['result']=='FAILED'))} distinct recorded URLs with failures.</p>
    <p>{sum(x['result']=='FAILED' for x in rows)} failed checks out of {len(rows)}.
    Transfers and image dimensions are separate checks. DOM rows record first observation and changes.
    Case IDs indicate when evidence was collected. Pending images remain unverified.</p>
    <table><thead><tr><th>Case</th><th>Check</th><th>Result</th><th>HTTP</th><th>ms</th><th>Resource</th><th>Evidence</th><th>Preview</th></tr></thead><tbody>{cells}</tbody></table>"""
