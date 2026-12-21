import asyncio, flow_graph
from nse_profile import check_nse, discover_nse
from structure import scan
from workflow import guard
from features import DISCOVER
from pydantic import BaseModel
from playwright.async_api import async_playwright
from urllib.parse import urlsplit
from fastapi import HTTPException
import shutil, os
from pathlib import Path
class Inspect(BaseModel):
    url:str
    browser_path:str=''
    selector:str=''
    nse:bool=False
async def inspect(cfg):
    if cfg.nse: check_nse(cfg.url)
    if urlsplit(cfg.url).scheme not in ('http','https') or not urlsplit(cfg.url).hostname: raise HTTPException(400,'HTTP(S) URL required')
    async with async_playwright() as pw:
        path=cfg.browser_path or next((str(p) for p in [Path(os.environ.get('PROGRAMFILES','C:/Program Files'))/'Google/Chrome/Application/chrome.exe',Path(os.environ.get('PROGRAMFILES(X86)','C:/Program Files (x86)'))/'Microsoft/Edge/Application/msedge.exe'] if p.exists()),None) or shutil.which('chromium') or shutil.which('google-chrome')
        browser=await pw.chromium.launch(executable_path=path,headless=True) if path else await pw.chromium.launch(channel='chrome',headless=True)
        try:
            page=await browser.new_page(service_workers="block"); await guard(page); await page.add_init_script('('+flow_graph.PROFILE+')()'); await page.goto(cfg.url,wait_until='domcontentloaded',timeout=30000)
            if cfg.nse:
                check_nse(page.url)
                dictionary=await discover_nse(page)
            items=await page.evaluate(DISCOVER)
            result={'items':items,'url':page.url,'groups':await scan(page,items)}
            rows=await flow_graph.snapshot(page,result['groups'])
            graph=await asyncio.to_thread(flow_graph.build,rows,result['groups'],[])
            result['plan']=graph['plan']
            result['explorer']=flow_graph.html(graph)
            if cfg.nse:
                result['dictionary']=dictionary
            if cfg.selector:
                result['match']=await page.evaluate('s=>{let a=[...document.querySelectorAll(s)];return {count:a.length,visible:a.filter(e=>e.getClientRects().length&&getComputedStyle(e).visibility==="visible").length}}',cfg.selector)
            return result
        finally: await browser.close()
