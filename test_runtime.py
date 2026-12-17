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
            await page.set_content("""<input type="search" id="query" oninput="setTimeout(()=>document.querySelector('output').textContent='Two matches',1100)"><output class="suggestions" id="results">Waiting</output><div id="ticker"></div><script>setInterval(()=>document.getElementById("ticker").textContent=Date.now(),100)</script>""")
            c={'steps':[],'id':'TC-002','selector':'#query'}
            await begin(page,'#query',c,tmp_path,2)
            await page.fill('#query','market')
            await finish(page,c,tmp_path,2)
            x=c['linked_outputs'][0]
            assert x['target']=='#results' and x['before']['text']=='Waiting'
            assert x['after']['text']=='Two matches' and (tmp_path/x['focus']).exists()
            await browser.close()
    asyncio.run(run())

def test_graph_runtime_plan():
    import flow_graph
    rows=[dict(css='#q',aliases=['input.search'],classes=['search'],tag='input',role='searchbox')]
    groups=[dict(title='Search',controls=[dict(selector='input.search',label='Lookup',links=[])])]
    case=dict(id='TC-3',selector='#q',action='fill',status='PASSED',steps=['Enter </script>'],
              linked_outputs=[dict(target='#matches',changed=True,via='Runtime observation')])
    graph=flow_graph.build(rows,groups,[case])
    assert graph['components']==[['#matches','#q']]
    assert graph['plan'][0]['target']=='#matches'
    assert graph['summary']['attempted']==1
    assert 'Enter </script>' not in flow_graph.html(graph)
