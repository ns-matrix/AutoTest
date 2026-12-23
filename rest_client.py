"""Explicit local REST requests. Never forward the Studio browser session."""
from pathlib import Path
from urllib.parse import urlsplit
from time import monotonic
from datetime import datetime
import re
import httpx
from fastapi import APIRouter, Request, HTTPException
import base64
from media_checks import IMAGE_TYPES
from fastapi.responses import HTMLResponse,JSONResponse
from workflow import check_url
from studio_extra import log

router=APIRouter()

@router.get('/client',response_class=HTMLResponse)
def client():
    return Path(__file__).with_name('client.html').read_text(encoding='utf8')

@router.post('/client/send')
async def send(request:Request):
    if (request.headers.get('origin')!=str(request.base_url).rstrip('/') or
        request.url.hostname not in ('localhost','127.0.0.1','::1') or
        request.headers.get('x-autotest')!='reviewed'):
        raise HTTPException(403,'Use the local Studio client')
    data=await request.json()
    if not isinstance(data,dict):raise HTTPException(400,'Expected an object')
    url=data.get('url','')
    method=data.get('method','')
    headers=data.get('headers',{})
    body=data.get('body','')
    if method not in ('GET','HEAD','OPTIONS','POST','PUT','PATCH','DELETE'):
        raise HTTPException(400,'Unsupported method')
    if method not in ('GET','HEAD','OPTIONS') and data.get('confirm') is not True:
        raise HTTPException(400,'Review and confirm the write request')
    if not isinstance(body,str) or len(body)>262144 or not isinstance(headers,dict):
        raise HTTPException(400,'Expected a text body up to 256K characters and JSON object headers')
    for key,value in headers.items():
        if (not re.fullmatch('[A-Za-z0-9_-]+',key) or not isinstance(value,str) or
            not re.fullmatch('[ -~]*',value) or key.lower() in
            ('host','connection','content-length','cookie','transfer-encoding','upgrade','proxy-authorization')):
            raise HTTPException(400,'Invalid or restricted header')
    try:
        p=urlsplit(url)
        if p.scheme not in ('http','https') or not p.hostname or p.username is not None or '\\' in url or p.fragment:
            raise ValueError()
        if httpx.URL(url).host.lower()!=p.hostname.lower():raise ValueError()
        check_url(url)
        auth=None
        if data.get('username'):
            if p.scheme!='https' and p.hostname not in ('127.0.0.1','localhost','::1'):
                raise HTTPException(400,'Basic authentication requires HTTPS or loopback')
            auth=httpx.BasicAuth(data['username'],data.get('password',''))
        started=monotonic()
        async with httpx.AsyncClient(timeout=15,trust_env=False,follow_redirects=False,auth=auth) as c:
            async with c.stream(method,url,headers=headers,content=body.encode() if method not in ('GET','HEAD','OPTIONS') else None) as r:
                ttfb=round((monotonic()-started)*1000,1)
                buf=bytearray()
                async for chunk in r.aiter_bytes(16384):
                    buf.extend(chunk)
                    if len(buf)>524288:break
                elapsed=round((monotonic()-started)*1000,1)
                log('API',f'REST client {method} · HTTP {r.status_code} · {elapsed} ms')
                mime=r.headers.get('content-type','').split(';')[0].strip().lower()
                image=mime in IMAGE_TYPES
                preview=('data:'+mime+';base64,'+base64.b64encode(buf).decode()) if image and buf and len(buf)<=524288 else None
                return JSONResponse(dict(preview=preview,status=r.status_code,ms=elapsed,ttfb=ttfb,time=datetime.now().astimezone().isoformat(),
                    headers={k:v for k,v in r.headers.items() if k in ('content-type','date','content-length','cache-control','retry-after','content-encoding')},
                    text=('Image response' if image else bytes(buf[:524288]).decode('utf8','replace')),truncated=len(buf)>524288),headers={'Cache-Control':'no-store'})
    except (httpx.HTTPError,httpx.InvalidURL,ValueError,TypeError) as exc:
        raise HTTPException(400,'Request failed · '+type(exc).__name__) from None
