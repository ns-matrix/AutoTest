from types import SimpleNamespace
from media_checks import MediaChecks, media_table
from app import safe_url

class Request:
    resource_type='image'
    url='https://example.test/photo.jpg?key=secret'
    failure='net::ERR_HTTP2_PROTOCOL_ERROR'

def test_media_errors(tmp_path):
    run={'case_id':'TC-006'}
    audit=MediaChecks(SimpleNamespace(on=lambda *args:None),run,safe_url)
    req=Request()
    audit.start(req)
    run['case_id']='TC-007'
    audit.failed(req)
    for code,mime in [(200,'image/webp'),(404,'image/png'),(200,'text/html'),(302,'text/html')]:
        audit.start(req)
        audit.response(SimpleNamespace(request=req,headers={'content-type':mime},status=code))
        audit.finished(req)
    audit.save(tmp_path)
    rows=run['media']
    assert rows[0]['case']=='TC-006'
    assert [r['result'] for r in rows]==['FAILED','PASSED','FAILED','FAILED','UNVERIFIED']
    assert 'secret' not in (tmp_path/'images.json').read_text()
    assert 'ERR_HTTP2_PROTOCOL_ERROR' in media_table(rows)
