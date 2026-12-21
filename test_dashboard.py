import csv,json,os,threading,time
from pathlib import Path
import pytest,uvicorn
from playwright.sync_api import sync_playwright
import app,dashboard
from apiscout.core import build

def fixture(folder):
    folder.mkdir()
    cases=[dict(id='TC-001',action='navigate',status='PASSED',reason='Document loaded'),
           dict(id='TC-002',action='search',status='FAILED',title='Search results',reason='No results',selector='#query',expected='=BAD()',failure_image='proof.jpg'),
           dict(id='TC-003',action='click',status='INCONCLUSIVE',reason='No expected value')]
    run=dict(cases=cases,status='completed',url='https://example.test',started='2026-12-21T08:00:00Z',duration_ms=3100)
    (folder/'result.json').write_text(json.dumps(run))
    (folder/'index.html').write_text('report')
    dashboard.export_cases(folder,run)
    build(folder/'scout',[dict(url='https://example.test/api/a',method='GET',status=500,case='TC-002',ms=400)])
    return dashboard.overview(folder)

def test_evidence(tmp_path):
    d=tmp_path/'0123456789ab'
    summary=fixture(d)
    assert summary['stats']['pass_pct']==50 and summary['stats']['total']==3
    assert 'TC-002 screenshot' in summary['missing']
    assert 'Missing artifacts' in summary['issues'] and 'HTTP or network errors' in summary['issues']
    assert summary['cases'][1]['calls']==1
    with (d/'cases.csv').open(encoding='utf-8-sig') as f:
        assert list(csv.DictReader(f))[1]['expected']=="'=BAD()"

@pytest.mark.skipif(not os.getenv('AUTOTEST_BROWSER'),reason='Browser required')
def test_view(tmp_path,monkeypatch):
    monkeypatch.setattr(app,'REPORTS',tmp_path)
    server=uvicorn.Server(uvicorn.Config(app.app,host='127.0.0.1',port=3892,log_level='error'))
    threading.Thread(target=server.run,daemon=True).start()
    try:
        for _ in range(80):
            if server.started:break
            time.sleep(.1)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
            page=browser.new_page()
            page.set_default_timeout(4000)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto('http://127.0.0.1:3892/dashboard')
            page.get_by_text('No saved runs.',exact=False).wait_for()
            fixture(tmp_path/'0123456789ab')
            page.click('#refresh')
            page.locator('#content').wait_for()
            for w in [1280,320]:
                page.set_viewport_size(dict(width=w,height=800))
                for tab in ['overview','cases','apis','files']:
                    page.click('[data-page='+tab+']')
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(w,tab)
                page.click('[data-page=overview]')
                page.get_by_text('Review failures').click()
                assert page.locator('.case').count()==1
                assert 'TC-002' in page.inner_text('#results')
            assert not errors
            browser.close()
    finally:server.should_exit=True
