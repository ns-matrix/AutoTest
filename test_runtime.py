import asyncio,os
import pytest
from playwright.async_api import async_playwright
from studio_extra import log,recent_events
from runtime_links import begin,finish

def test_redaction():
    log('LLM input','Bearer sampleKey')
    assert 'sampleKey' not in recent_events()[-1]['content']

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Browser required')
def test_dynamic(tmp_path):
    async def run():
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            page=await browser.new_page()
            await page.set_content("""<input type="search" id="query" oninput="setTimeout(()=>document.querySelector('output').textContent='Two matches',1100)"><output class="suggestions" id="results">Waiting</output>""")
            c={'steps':[],'id':'TC-002','selector':'#query'}
            await begin(page,'#query',c,tmp_path,2)
            await page.fill('#query','market')
            await finish(page,c,tmp_path,2)
            x=c['linked_outputs'][0]
            assert x['target']=='#results' and x['before']['text']=='Waiting'
            assert x['after']['text']=='Two matches' and (tmp_path/x['focus']).exists()
            await browser.close()
    asyncio.run(run())
