"""Control-level proofs and optional Selenium input for saved replays."""
import asyncio
import os
from pathlib import Path

class DisabledControl(Exception):
    pass

ARROWS = r"""root=>{
 const path=e=>{
   let parts=[];
   for(let n=e;n;n=n.parentElement){
     if(n.id&&document.querySelectorAll('#'+CSS.escape(n.id)).length===1){
       parts.unshift('#'+CSS.escape(n.id));break
     }
     let k=1,p=n;while(p=p.previousElementSibling)if(p.tagName===n.tagName)k++;
     parts.unshift(n.localName+':nth-of-type('+k+')')
   }
   return parts.join(' > ')
 };
 const controls=[];
 for(const el of root.querySelectorAll('button,[role=button],.slick-arrow,.swiper-button-next,.swiper-button-prev,.owl-next,.owl-prev')){
   if(!el.getClientRects().length||el.closest('form,a[href]')||getComputedStyle(el).visibility==='hidden')continue;
   let label=(el.getAttribute('aria-label')||el.title||el.innerText||'').trim()
   const description=[label,el.title,el.innerText].join(' ')
   if(/delete|remove|submit|pay|purchase|logout|send|confirm|buy|sell/i.test(label))continue
   const cls=String(el.className)
   const known=/slick-|swiper-|owl-|carousel-|splide|flickity/i.test(cls)
   let direction=/^(next( slide)?|right|›|→|❯|»)$/.test(label.toLowerCase())?'next':
     /^(prev(ious)?( slide)?|left|‹|←|❮|«)$/.test(label.toLowerCase())?'previous':
     known&&/next/i.test(cls)?'next':known&&/prev/i.test(cls)?'previous':null
   if(!direction)continue
   controls.push({selector:path(el),evidence_selector:path(root),direction,
      action:'click',title:'Check '+direction+' carousel control'})
 }
 return controls.some(x=>x.direction==='next')&&controls.some(x=>x.direction==='previous')?
   controls.sort((a,b)=>a.direction.localeCompare(b.direction)).slice(0,8):[]
}"""

POSITION = """root=>{
 const r=root.getBoundingClientRect(), result=[];
 for(const el of [root,...root.querySelectorAll('*')].slice(0,350)){
    if(el.matches('button,[role=button],svg,path')||el.closest('button'))continue;
    const b=el.getBoundingClientRect()
    if(b.width<10||b.height<6)continue
    const active=el.matches('.active,.slick-active,.swiper-slide-active,[aria-current=true],[aria-hidden=false]')
    result.push([Math.round(b.left-r.left),Math.round(b.top-r.top),Math.round(el.scrollLeft),active,el.getAttribute('data-index'),el.getAttribute('data-slick-index')])
 }
 return JSON.stringify(result)
}"""

async def arrows(page,roots):
    out={}
    for root in roots:
        for node in (await page.locator(root).all())[:10]:
            for item in await node.evaluate(ARROWS):
                out[item['selector']]=item
    return list(out.values())

async def mark(page,selector,path,label):
    loc=page.locator(selector).first
    await loc.scroll_into_view_if_needed(timeout=2500)
    overlay=await loc.evaluate_handle("""(el,label)=>{
      const r=el.getBoundingClientRect(),d=document.createElement('div')
      d.style.cssText='position:fixed;pointer-events:none;z-index:2147483647;border:3px solid #ff5900;box-shadow:0 0 0 2px white;border-radius:5px;box-sizing:border-box'
      Object.assign(d.style,{left:r.left-3+'px',top:r.top-3+'px',width:r.width+6+'px',height:r.height+6+'px'})
      const tag=document.createElement('span');tag.textContent=label
      tag.style.cssText='position:absolute;background:#982800;color:white;font:bold 13px Arial;padding:5px 8px;white-space:nowrap'
      tag.style[r.top>32?'bottom':'top']='100%';tag.style[r.left>innerWidth-220?'right':'left']='0'
      d.append(tag);document.documentElement.append(d);return d
    }""",label,timeout=2500)
    try:
        await page.screenshot(path=str(path),type='jpeg',quality=90,timeout=4000)
    finally:
        await overlay.evaluate('el=>el.remove()')
        await overlay.dispose()

async def movement(root,before,case):
    for _ in range(24):
        await asyncio.sleep(.12)
        current=await root.evaluate(POSITION,timeout=2000)
        if current!=before:
            case['steps'].append('Observed a change in slide position or active state')
            case.update(status='PASSED',reason='Carousel state changed after click. Direction and causality unverified.')
            return
    case.update(status='FAILED',reason='No measured slide movement or active state change within the observation window')

def start_driver(path,headed):
    from selenium import webdriver
    from selenium.webdriver.chrome.service import Service
    driver_path=os.getenv('AUTOTEST_CHROMEDRIVER','')
    if not Path(driver_path).is_file():
        raise RuntimeError('Set AUTOTEST_CHROMEDRIVER to the matching local ChromeDriver executable')
    options=webdriver.ChromeOptions()
    if path:
        options.binary_location=path
    if not headed:
        options.add_argument('--headless=new')
    options.add_argument('--window-size=1280,800')
    options.add_argument('--disable-background-networking')
    options.add_argument('--disable-dev-shm-usage')
    return webdriver.Chrome(service=Service(executable_path=driver_path),options=options)

def dispatch(driver,step):
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    target=WebDriverWait(driver,8).until(EC.element_to_be_clickable((By.CSS_SELECTOR,step.selector)))
    if step.action in ('click','link'):
        target.click()
    elif step.action in ('fill','search'):
        target.clear()
        target.send_keys(step.value)
        if step.action=='search':
            target.send_keys(Keys.ENTER)
    elif step.action=='press':
        keys={'Enter':Keys.ENTER,'Escape':Keys.ESCAPE,'Tab':Keys.TAB,'Space':Keys.SPACE,'ArrowDown':Keys.ARROW_DOWN,'ArrowUp':Keys.ARROW_UP}
        if step.value not in keys and len(step.value)!=1:
            raise ValueError('Unsupported Selenium key. Use Playwright replay.')
        target.send_keys(keys.get(step.value,step.value))
