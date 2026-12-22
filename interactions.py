from insights import read_region
import asyncio
from urllib.parse import urlsplit
from playwright.async_api import expect
from workflow import check_url

STATE = """e=>JSON.stringify([e.innerText,e.matches(':disabled'),e.getAttribute('aria-disabled'),
e.getAttribute('aria-expanded'),e.getAttribute('aria-selected'),e.checked,
e.type==='password'?null:e.value,e.getClientRects().length>0])"""

async def state(page, selector):
    loc=page.locator(selector)
    return await loc.evaluate(STATE, timeout=1500) if await loc.count() else None

async def verify(page, step, case, previous=None):
    if not step.expected_selector:
        return
    target=page.locator(step.expected_selector)
    case['expected']=f'{step.expected_selector} {step.condition} {step.expected_text}'.strip()
    await expect(target).to_be_visible(timeout=7000)
    if step.condition=='enabled':
        await expect(target).to_be_enabled(timeout=7000)
    elif step.condition=='disabled':
        await expect(target).to_be_disabled(timeout=7000)
    elif step.condition=='changed':
        for _ in range(60):
            if await state(page,step.expected_selector)!=previous:
                break
            await asyncio.sleep(.1)
        else:
            raise AssertionError('Output B stayed unchanged')
    if step.expected_text:
        await expect(target).to_contain_text(step.expected_text,timeout=7000)
    case['steps'].append('Verify '+case['expected'])
    case.update(status='PASSED',reason='Verified '+case['expected'])

async def visit(page, loc, step, case, directory, number, clean, driver=None, media=None):
    """Follow the real link, record the destination and restore the source."""
    source=page.url
    href=await loc.evaluate("e=>e.matches('a[href]:not([download])')?e.href:null",timeout=4000)
    if not href or urlsplit(href).scheme not in ('http','https'):
        raise AssertionError('Expected a navigable HTTP(S) anchor')
    check_url(href)
    popups=[]
    def on_popup(tab):
        popups.append(tab)
    documents=[]
    def response(r):
        if r.request.resource_type=='document':
            documents.append((r.url.split('#')[0],r.status))
    page.on('popup',on_popup)
    page.context.on('response',response)
    destination=page
    try:
        if driver:
            from controls import dispatch
            await asyncio.to_thread(dispatch,driver,step)
        else:
            await loc.click(timeout=8000)
        for _ in range(60):
            if popups or page.url!=source or any(u==href.split('#')[0] for u,_ in documents):
                break
            await asyncio.sleep(.1)
        else:
            raise AssertionError('Link did not open a destination')
        destination=popups[0] if popups else page
        await destination.wait_for_load_state('domcontentloaded',timeout=12000)
        await destination.locator('body').wait_for(timeout=6000)
        await asyncio.sleep(.4)
        url=destination.url
        status=next((s for u,s in reversed(documents) if u==url.split('#')[0]),None)
        name=f'{number}-destination.jpg'
        if media:
            try: await media.inspect(destination)
            except Exception: case['steps'].append('Destination image state unavailable')
        await destination.screenshot(path=str(directory/name),full_page=True,timeout=8000)
        case['destination']=dict(url=clean(url),title=await destination.title(),http=status,
            text=(await destination.locator('body').inner_text(timeout=3000))[:1600],image=name)
        try:
            region=step.data_selector or step.expected_selector or 'body'
            target=destination.locator(region).first
            if not await target.is_visible():
                region='body'
                target=destination.locator(region)
            case['data']=await read_region(target,region,step.data_offset,step.data_tolerance)
        except Exception as exc:
            case['capture_note']=type(exc).__name__
        case['steps'].append('Inspect '+clean(url))
        if status and status>=400:
            raise AssertionError('Destination HTTP '+str(status))
        if not case['destination']['text'] and not step.expected_selector:
            raise AssertionError('No visible destination text')
        if url!=href and not step.expected_selector:
            case.update(status='INCONCLUSIVE',reason='URL changed or redirected. Verify final destination.')
        else:
            case.update(status='PASSED',reason='Destination loaded · '+clean(url))
        await verify(destination,step,case)
    finally:
        page.remove_listener('popup',on_popup)
        page.context.remove_listener('response',response)
        for tab in popups:
            if not tab.is_closed():
                await tab.close()
        if page.url!=source:
            try:
                await page.go_back(wait_until='domcontentloaded',timeout=9000)
            except Exception:
                pass
            if page.url!=source:
                await page.goto(source,wait_until='domcontentloaded',timeout=12000)
        await loc.wait_for(state='attached',timeout=5000)
        case['steps'].append('Returned to '+clean(source))
