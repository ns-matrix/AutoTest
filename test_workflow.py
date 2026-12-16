from datetime import datetime, timezone
from workflow import clock, metrics, permitted, selection
import pytest

def test_clock():
    ref=datetime(2026,12,16,0,0,3,tzinfo=timezone.utc)
    assert clock('23:59:59','%H:%M:%S',4,0,ref)[2]['delta_s']==-4
    assert clock('05:30','%H:%M',0,330,ref)[0]=='PASSED'
    assert clock('15/12/2026','%d/%m/%Y',60,0,ref)[0]=='FAILED'
    assert clock('pending','%H:%M',10,0,ref)[0]=='INCONCLUSIVE'

def test_offline(monkeypatch):
    monkeypatch.setenv('AUTOTEST_OFFLINE','1')
    monkeypatch.setenv('AUTOTEST_HOSTS','qa.lan')
    assert permitted('http://qa.lan:8080')
    assert not permitted('https://qa.lan.example')
    assert not permitted('https://qa.lan@remote.example')

def test_targets():
    r=dict(atomic=True,workflow=[1,2,3],cases=[dict(id=str(i),status=s) for i,s in enumerate(['PASSED','FAILED','SKIPPED'])])
    assert selection(r,'failed')==([1,2],['1'])
    assert selection(r,'0')==([1],['0'])
    assert metrics(r)['pass_pct']==50

def test_inference():
    from workflow import infer_format
    assert infer_format('10:15 PM')=='%I:%M %p'
    assert infer_format('2026-12-16')=='%Y-%m-%d'
    assert infer_format('12/05/2026') is None

def test_inconclusive_and_missing_cases():
    from fastapi import HTTPException
    r=dict(atomic=True,workflow=[1],cases=[dict(id='TC-001',status='INCONCLUSIVE')])
    assert metrics(r)['pass_pct'] is None
    with pytest.raises(HTTPException):
        selection(r,'failed')
    with pytest.raises(HTTPException):
        selection(r,'TC-008')
