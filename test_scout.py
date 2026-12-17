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
        if p.is_file():assert '/hidden' not in p.read_text() and 'secret=value' not in p.read_text()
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
