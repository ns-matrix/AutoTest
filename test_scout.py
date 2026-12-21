import json,threading,os
from pathlib import Path
import pytest
from typer.testing import CliRunner
from apiscout.cli import app
from apiscout.core import normalize,classify,stats,build
from examples.mock import Demo,ThreadingHTTPServer

def test_model():
    assert normalize('https://example.org/users/123?token=raw')=='/users/{id}'
    assert classify('GET',[dict(status=401)],200)=='Auth-required'
    assert classify('DELETE',[],200)=='Not testable'
    assert stats([1,2,3,4])['p95']==4

def test_export(tmp_path):
    build(tmp_path,[dict(method='GET',url='https://demo.test/token/hidden?secret=value',status=200),
                    dict(method='POST',url='https://other.test/items',source='spec')])
    for p in tmp_path.rglob('*'):
        if p.suffix=='.zip':
            import zipfile
            with zipfile.ZipFile(p) as archive:
                for name in archive.namelist():
                    assert archive.read(name)==(tmp_path/'postman'/name).read_bytes()
        elif p.is_file():assert '/hidden' not in p.read_text() and 'secret=value' not in p.read_text()
    coll=json.loads((tmp_path/'postman/collection.json').read_text())
    assert len(coll['item'])==2 and '{{baseUrl2}}' in str(coll)

@pytest.mark.skipif(not os.environ.get('AUTOTEST_BROWSER'),reason='Chromium required')
def test_demo(tmp_path):
    site=ThreadingHTTPServer(('127.0.0.1',0),Demo)
    threading.Thread(target=site.serve_forever,daemon=True).start()
    try:
        result=CliRunner().invoke(app,['scan','http://127.0.0.1:'+str(site.server_port),'--out',str(tmp_path),'--window','2','--runs','1','--offline-check'])
        assert result.exit_code==0,(result.output,result.exception)
        data=json.loads((tmp_path/'report.json').read_text())
        assert data['counts']=={'Healthy':1,'Degraded':1,'Failing':1,'Auth-required':1},data
        assert 'Endpoints<b>4' in (tmp_path/'report.html').read_text()
    finally:site.shutdown()

def test_spec_and_diff(tmp_path):
    spec=tmp_path/'api.yml'
    spec.write_text('paths:\n  /users/{userId}:\n    get: {}\n  /admin:\n    post: {}\n')
    result=CliRunner().invoke(app,['scan','https://local.invalid','--spec-only','--spec',str(spec),'--out',str(tmp_path)])
    assert result.exit_code==0,result.exception
    assert 'Documented only' in (tmp_path/'report.html').read_text()
    build(tmp_path,[dict(url='https://local.invalid/users/2',method='GET',status=200)])
    build(tmp_path,[dict(url='https://local.invalid/users/4',method='GET',status=500)],baseline=tmp_path/'report.json')
    assert json.loads((tmp_path/'report.json').read_text())['diff']['regressions']==['GET https://local.invalid/users/{id}']

@pytest.mark.skipif(not os.environ.get('AUTOTEST_BROWSER'),reason='Chromium required')
def test_case_filters(tmp_path):
    from playwright.sync_api import sync_playwright
    from jsonschema import Draft7Validator
    from apiscout.core import ROOT
    url='https://demo.test/api/v1/quotes/123'
    build(tmp_path,[dict(url=url,method='GET',source='spec'),
                    dict(url=url,method='GET',case='TC-001',status=200,ms=42),
                    dict(url=url,method='GET',case='TC-002',status=500,ms=400),
                    dict(url='https://demo.test/orders',method='POST',case='TC-001',status=403)])
    data=json.loads((tmp_path/'report.json').read_text())
    assert data['coverage']==dict(documented=1,observed=2,matched=1,percent=100.0,requests=3,timed=2,failures=2)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
        p=b.new_page()
        p.set_default_timeout(3000)
        p.goto((tmp_path/'report.html').as_uri()+'?case=TC-001')
        assert p.locator('tbody tr').count()==2
        p.locator('#errors').click()
        assert p.locator('tbody tr.bad').count()==1
        assert 'POST' in p.locator('tbody').inner_text()
        p.locator('#by-case').select_option('TC-002')
        p.locator('#by-category').select_option('quotes')
        assert '500' in p.locator('tbody').inner_text()
        p.evaluate("Object.defineProperty(navigator,'clipboard',{value:undefined})")
        p.get_by_text('Copy tests',exact=True).click()
        assert 'pm.test' in p.locator('#output').input_value()
        with p.expect_download() as event:p.locator('#saveSet').click()
        coll=json.loads(event.value.path().read_text())
        Draft7Validator(json.loads((ROOT/'schema.json').read_text())).validate(coll)
        assert len(coll['item'])==1 and coll['item'][0]['request']['method']=='GET'
        b.close()

@pytest.mark.skipif(not os.environ.get('AUTOTEST_BROWSER'),reason='Chromium required')
def test_waterfall(tmp_path):
    from playwright.sync_api import sync_playwright
    build(tmp_path,[dict(method='GET',url='https://demo.test/prices',case='TC-001',time='2026-12-17T10:00:00.050Z',status=500,ms=50),
                    dict(method='GET',url='https://demo.test/prices',case='TC-002',time='2026-12-17T10:00:00Z',status=200,ms=100,ttfb=25),
                    dict(method='GET',url='https://demo.test/prices',status=200,ms=18)])
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'])
        p=b.new_page()
        p.set_default_timeout(3000)
        p.goto((tmp_path/'report.html').as_uri())
        assert p.locator('.bar').count()==2
        assert '1 without start' in p.locator('#caption').inner_text()
        assert p.locator('.bar i').evaluate('e=>e.style.width')=='25%'
        assert p.locator('.bar').nth(1).evaluate('e=>e.style.width')=='50%'
        p.locator('#errors').click()
        assert p.locator('.bar').count()==1
        p.locator('.bar').click()
        assert 'TC-001' in p.locator('#detailTime').inner_text()
        p.locator('#by-case').select_option('TC-002')
        assert p.locator('.bar').count()==0
        b.close()
