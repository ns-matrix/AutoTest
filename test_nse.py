import os,asyncio
from pathlib import Path
import pytest
from playwright.async_api import async_playwright
from fastapi import HTTPException
from nse_profile import check_nse,discover_nse
import app

def test_host():
    check_nse('https://www.nseindia.in/')
    for url in ('https://www.nseindia.in.example.org','http://nseindia.in','https://nseindia.in@other.example'):
        with pytest.raises(HTTPException):
            check_nse(url)

PAGE="""<nav>Market Data</nav><input id="search" type="search" placeholder="Search by Company">
<section class="breadth"><h2>Market Statistics</h2>Stock Traded 3,522 Advances 1,220 Declines 2,184 Unchanged 118</section>
<div id="indices"><button aria-label="Previous" onclick="track.style.transform='translateX(0)'">‹</button>
<div id="track"><span>NIFTY 50</span> 25,759.55 <span>NIFTY NEXT 50</span> 72,911.40</div>
<button aria-label="Next" onclick="track.style.transform='translateX(40px)'">›</button></div>
<span id="stamp">Updated: 16-Dec-2026 12:03 IST</span>
<table id="turn"><tr><th>Products</th><th>Volume</th><th>Open Interest</th><th>Updated At</th></tr>
<tr><td>Equity</td><td>12.5</td><td>-</td><td>12:00</td></tr></table>
<a href="/reports">Daily Report</a><a href="https://other.example/">IPO</a>
<button role="tab" aria-controls="chart" onclick="chart.hidden=false">1D</button><div hidden id="chart">Period</div>"""

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Browser required')
def test_profile(tmp_path,monkeypatch):
    async def route(r):
        await r.fulfill(content_type='text/html',body=PAGE if r.request.url.endswith('/') else '<h1>Daily Report</h1>')
    async def fixture(page):
        await page.context.route('**/*',route)
    monkeypatch.setattr(app,'guard',fixture)
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    monkeypatch.setenv('AUTOTEST_HOSTS','www.nseindia.in')
    async def run():
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            page=await browser.new_page()
            await fixture(page)
            await page.goto('https://www.nseindia.in/')
            items=await discover_nse(page)
            assert sum(x['check']=='arrow' for x in items)==2
            assert {'breadth','turnover','query','timestamp','quotes','tab','destination'}<={x['check'] for x in items}
            assert not any(x['label']=='IPO' for x in items)
            await page.set_content(Path('index.html').read_text(encoding='utf8'))
            await page.route('**/inspect',lambda r:r.fulfill(json=dict(dictionary=items,url='https://www.nseindia.in/')))
            await page.locator('#nsePanel summary').first.click()
            await page.locator('#nseScan').click()
            await page.locator('#nseActions').wait_for(timeout=4000)
            await page.evaluate("document.querySelectorAll('#nseGroups input').forEach(x=>x.checked=true)")
            await page.get_by_text('Load selected checks',exact=True).click()
            steps=await page.evaluate("JSON.parse(document.querySelector('#s').value)")
            assert len(steps)==len(items)
            await browser.close()
        cfg=app.Run(url='https://www.nseindia.in/',steps=steps,base_url='',mode='selector',allow_interactions=True,browser_path=os.environ['AUTOTEST_BROWSER'])
        rid=(await app.start(cfg))['id']
        await asyncio.gather(*list(app.jobs))
        result=app.runs[rid]
        assert result['summary']['PASSED']==len(steps)+1,[(c['title'],c['reason']) for c in result['cases'] if c['status']!='PASSED']
    asyncio.run(run())
