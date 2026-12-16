"""NSE website QA profile. Discover selectors locally from the rendered page."""
import asyncio
from urllib.parse import urlsplit
from fastapi import HTTPException
from controls import ARROWS

HOSTS={'www.nseindia.in','nseindia.in','www.nseindia.com','nseindia.com'}

def check_nse(url):
    p=urlsplit(url)
    if p.scheme!='https' or p.hostname not in HOSTS or p.username or p.port not in (None,443):
        raise HTTPException(400,'Use an HTTPS NSE India page for this profile')

SCAN=r"""()=>{
 const visible=e=>e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'
 const text=e=>(e.innerText||'').replace(/\s+/g,' ').trim()
 const all=q=>[...document.querySelectorAll(q)].filter(visible)
 const unique=s=>document.querySelectorAll(s).length===1
 function css(e){
   let parts=[]
   for(let n=e;n;n=n.parentElement){
     const tag=n.localName
     const choices=[]
     if(n.id)choices.push('#'+CSS.escape(n.id))
     for(const a of ['data-testid','name','aria-label','placeholder'])
       if(n.getAttribute(a))choices.push(tag+'['+a+'='+CSS.escape(n.getAttribute(a))+']')
     for(const c of n.classList)if(!/^(active|show|disabled|selected|slick-active|current|open)$/.test(c))choices.push(tag+'.'+CSS.escape(c))
     const best=choices.find(unique)
     if(best){parts.unshift(best);break}
     let i=1,p=n;while(p=p.previousElementSibling)if(p.localName===tag)i++
     parts.unshift(tag+':nth-of-type('+i+')')
   }
   return parts.join(' > ')
 }
 const entries=[],seen=new Set()
 function add(group,label,e,check='visible',action='visible',extra={}){
   if(!visible(e)||entries.length>=300)return
   const selector=css(e),key=selector+'|'+action
   if(seen.has(key))return
   seen.add(key)
   entries.push({group,label:label.slice(0,100),selector,tag:e.localName,id:e.id,
     classes:[...e.classList],parent:e.parentElement?css(e.parentElement):'',
     check,action,...extra})
 }
 const labels=all('h1,h2,h3,h4,h5,h6,strong,span,div,p,small,label').filter(e=>e.childElementCount<4)
 const exact=re=>labels.find(e=>re.test(text(e)))
 const region=(node,re)=>{for(let n=node;n&&n!==document.body;n=n.parentElement)if(re.test(text(n)))return n}
 add('Market statistics','Market breadth',region(exact(/^market statistics$/i),/advances.*declines.*unchanged/i),'breadth')
 const table=all('table').find(t=>/products/i.test(text(t))&&/open interest/i.test(text(t))&&/updated at/i.test(text(t)))
 add('Turnover','Market turnover rows',table,'turnover')
 const nifty=exact(/^NIFTY 50$/i)
 const strip=region(nifty,/NIFTY NEXT 50/i)||all('main .slick-slider,main .swiper,main .owl-carousel').find(e=>/NIFTY 50/i.test(text(e)))
 add('Indices','NIFTY index strip',strip,'quotes')
 add('Chart','Index chart',all('main .highcharts-container,main canvas,main [role=img],main svg.highcharts-root').find(e=>e.getBoundingClientRect().width>220))
 for(const e of all('button,[role=tab],a').filter(e=>/^(1D|1W|1M|3M|6M|1Y|5Y|YTD)$/i.test(text(e)))){
   const panel=document.getElementById(e.getAttribute('aria-controls'))
   if(panel&&e.getAttribute('role')==='tab'&&!e.closest('form')&&(!e.href||e.getAttribute('href').startsWith('#')))
      add('Chart','Period '+text(e),e,'tab','click',{expected_selector:css(panel),identity:text(e)})
   else add('Chart','Period '+text(e),e)
 }
 const search=all('input:not([type=password])').find(e=>e.type==='search'||/search.*(company|index|symbol)|company.*index/i.test(e.placeholder))
 if(search){
   add('Search','Search input',search)
   const out=document.getElementById(search.getAttribute('aria-controls')||search.getAttribute('aria-owns'))
   add('Search','Enter a company or index',search,'query','fill',out?{expected_selector:css(out)}:{})
 }
 const stamp=labels.find(e=>/\d{1,2}-[A-Za-z]{3}-\d{4}\s+\d\d?:\d\d\s*IST/i.test(text(e))&&text(e).length<90)
 add('Timestamps','Published time (IST)',stamp,'timestamp')
 add('Navigation','Primary navigation',all('nav,[role=navigation]').find(e=>/market data|invest|trade/i.test(text(e))))
 add('Quick links','Quick Links',exact(/^quick links$/i))
 add('Footer','Footer',all('footer,[role=contentinfo]').at(0))
 for(const e of all('a[href]')){
   const title=text(e)
   if(!title||title.length>90||e.hasAttribute('download'))continue
   let u;try{u=new URL(e.href)}catch{continue}
   if(u.origin!==location.origin||!/^https?:$/.test(u.protocol)||u.hash||u.search||u.username||u.password||u.href===location.href)continue
   if(/logout|sign.?out|login|register|delete|order|payment|download|subscribe|\.pdf$|\.zip$/i.test(title+' '+u.pathname))continue
   const known=/^(option chain|market turnover|listings|listing|ipo|circulars|daily report|holidays|corporates|press releases|contact us|equity market watch|indices watch|pre-open market|52 week (high|low))$/i.test(title)
   add(known?'Market links':e.closest('footer')?'Footer':'Other links',title,e,known?'destination':'visible',known?'link':'visible',{identity:title,path:u.pathname})
 }
 for(const e of all('button,[role=button],[role=tab],select,input:not([type=password]),textarea,[role=combobox]')){
   add('Other controls',e.getAttribute('aria-label')||e.title||e.placeholder||text(e)||e.name||e.localName,e)
 }
 return entries
}"""

async def discover_nse(page):
    try:
        await page.wait_for_function("()=>document.body.innerText.includes('NIFTY 50') || document.querySelector('table tbody td')",timeout=4000)
    except Exception:
        pass
    items=await page.evaluate(SCAN)
    for item in list(items):
        if item['check']!='quotes':
            continue
        node=page.locator(item['selector'])
        for _ in range(4):
            found=await node.evaluate(ARROWS)
            if found:
                for x in found:
                    meta=await page.locator(x['selector']).evaluate("e=>({tag:e.localName,id:e.id,classes:[...e.classList]})")
                    items.append(dict(**x,**meta,group='Indices',check='arrow',label=x['title'],parent=x['evidence_selector']))
                break
            node=node.locator('..')
            if not await node.count() or await node.evaluate("e=>e===document.body"):break
    return items

async def verify_data(loc,kind,case):
    from insights import timings
    from workflow import stamp
    import re
    case['expected']={'breadth':'Four market breadth values and matching sum','quotes':'A numeric NIFTY 50 quotation',
        'turnover':'At least one populated product row','timestamp':'Parseable published date and time'}[kind]
    case['steps'].append('Read rendered data and check '+case['expected'])
    for _ in range(12):
        text=await loc.inner_text(timeout=2000)
        if kind=='breadth':
            nums=[re.search(r'\b'+name+r'\s*([\d,]+)',text,re.I) for name in ['Stocks? Traded','Advances','Declines','Unchanged']]
            if all(nums):
                values=[int(x[1].replace(',','')) for x in nums]
                if values[0]>0:
                    case['reason']=f'Traded {values[0]} · Advances {values[1]} · Declines {values[2]} · Unchanged {values[3]}'
                    case['status']='PASSED' if values[0]==sum(values[1:]) else 'FAILED'
                    return
        if kind=='turnover':
            rows=await loc.locator('tr').evaluate_all("""rows=>rows.filter(r=>r.getClientRects().length&&r.querySelectorAll('td').length>=3&&/[0-9]/.test(r.cells[1].innerText)).length""")
            if rows:
                case.update(status='PASSED',reason=f'{rows} displayed rows with numeric volume')
                return
        if kind=='quotes':
            quote=re.search(r'NIFTY\s+50\s+([\d,]+\.\d+)',text,re.I)
            if quote:
                case.update(status='PASSED',reason='Displayed NIFTY 50 · '+quote[1])
                return
        if kind=='timestamp':
            samples=timings(dict(captured=stamp(),timestamps=[],excerpt=text),330,60)
            t=next((t for t in samples if 'delta_s' in t and 'IST' in t['display']),None)
            if t:
                case.update(status='PASSED',reason='Timestamp parsed · '+t['note']+' · freshness informational',clock=t)
                return
        await asyncio.sleep(.35)
    case.update(status='INCONCLUSIVE',reason='Required data unavailable or unrecognized after waiting')

async def validate_target(page,loc,s):
    check_nse(page.url)
    await loc.wait_for(state='visible',timeout=6500)
    if s.nse_check=='destination':
        from urllib.parse import urljoin
        href=urljoin(page.url,await loc.get_attribute('href') or '')
        check_nse(href)
        if urlsplit(href).path!=s.nse_path or urlsplit(href).query or urlsplit(href).netloc!=urlsplit(page.url).netloc:
            raise AssertionError('Destination changed. Scan NSE again.')
    if s.nse_label and ' '.join((await loc.inner_text()).split())!=s.nse_label:
        raise AssertionError('Control label changed. Scan NSE again.')
    if s.nse_check=='arrow':
        found=await page.locator(s.evidence_selector).evaluate(ARROWS)
        if not any(x['selector']==s.selector and x['direction']==s.direction for x in found):
            raise AssertionError('Arrow changed. Scan NSE again.')
    if s.nse_check=='query' and not await loc.evaluate("e=>e.matches('input:not([type=password])')&&(e.type==='search'||/search|company|index/i.test(e.placeholder))"):
        raise AssertionError('Search input changed. Scan NSE again.')
