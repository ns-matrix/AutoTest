from features import validate_plan,css_color
from app import app,Run,redact
from fastapi.testclient import TestClient
items=[dict(selector='#tab',role='tab',tag='button',type=''),dict(selector='#delete',role='',tag='button',type=''),dict(selector='#search',role='',tag='input',type='search')]
def test_plan():
 assert validate_plan([dict(action='click',selector='#tab'),dict(action='click',selector='#delete'),dict(action='fill',selector='#search',value='abc')],items)==[dict(action='click',selector='#tab'),dict(action='fill',selector='#search',value='abc')]
def test_css():assert css_color('bad;','blue')=='blue'
def test_redact():assert redact({'token':'x'})=={'token':'[REDACTED]'}
def test_dashboard():assert TestClient(app).get('/').status_code==200
def test_invalid():assert TestClient(app).post('/run',json={'url':'file:///tmp'}).status_code==400
from manual import group,observation

def test_group():
 e=[dict(action='fill',at=1,url='x'),dict(action='click',at=2,url='x'),dict(action='click',at=3,url='x')];assert list(map(len,group(e)))==[2,1]
def test_observation():
 assert observation('Here is my thinking','fallback')=='fallback'
 assert observation('{"observation":"The field was recorded."}','fallback')=='The field was recorded.'
 assert observation('{"observation":"PASSED"}','fallback')=='fallback'
from mapping import correlate,matches

def test_mapping():
 a=[{'id':'API-1','url':'https://example.com/api','json':{'data':[{'name':'NIFTY 50','last':25589.5,'high':25820}]}}]
 r=correlate(a,'NIFTY 50 25,589.50','/api',['$.data[0].last','$.data[0].high']);assert [x['status'] for x in r]==['MATCH','NOT FOUND']
 assert not matches(12,'312')

def test_report(tmp_path):
 from report import render
 render({'url':'https://example.com','status':'completed','cases':[],'api_inventory':[{'id':'API-1','url':'https://example.com/api','method':'GET','status':200,'json':{'secret':'sample'}}]},tmp_path)
 assert 'sample' not in (tmp_path/'index.html').read_text();assert (tmp_path/'api.json').exists()

def test_missing_vision(tmp_path):
 import asyncio
 from features import vision
 assert 'missing paired' in asyncio.run(vision(Run(url='https://example.com'),{'status':'OBSERVED','before':None},tmp_path))

def test_report_case(tmp_path):
 from report import render
 render({'url':'https://example.com','status':'error','cases':[dict(id='TC-1',action='click',selector='#a',expected='Visible',status='OBSERVED',reason='Recorded',steps=['Click'],before=None,after=None,api=[])]},tmp_path)
 t=(tmp_path/'index.html').read_text();assert 'Test case summary' in t and 'Evidence unavailable' in t and 'Review pending' not in t

def test_separate_vision():
 from upgrade import vision_config
 c=vision_config(Run(url='https://example.com',api_key='text',vision_url='http://localhost:8000/v1',vision_model='vision'))
 assert c.model=='vision' and c.api_key==''

def test_context_report(tmp_path):
 from report import render
 (tmp_path/'a.jpg').write_bytes(b'example')
 render({'url':'https://example.com','status':'completed','cases':[dict(id='TC-1',action='click',selector='#a',expected='Visible',status='OBSERVED',reason='Recorded',steps=['Click'],before_context='a.jpg',before_context_caption='Chart visible',api=[])]},tmp_path)
 t=(tmp_path/'index.html').read_text();assert 'Chart visible' in t and 'Expected versus actual' in t

def test_group_auto():
 from upgrade import workflow_groups
 a=dict(action='fill',selector='#search',steps=['Fill'],status='INCONCLUSIVE',reason='Filled',expected='Input',api=[])
 b=dict(action='press',selector='#search',steps=['Enter'],status='PASSED',reason='Found',expected='Result',api=[])
 assert workflow_groups([a,b])[0]['steps']==['Fill','Enter']

def test_regression_added_removed():
 from studio_extra import compare
 a=dict(id='TC-1',action='click',selector='#x',status='PASSED',reason='OK')
 b=dict(a,status='FAILED',reason='Missing')
 assert compare([a],[b])[0]['current']=='FAILED'
 assert compare([a],[])[0]['current']=='NOT RUN'

def test_chat_endpoint_mock(monkeypatch):
 import app as module
 async def fake(cfg,messages,limit):return 'Hello'
 monkeypatch.setattr(module,'ask',fake)
 assert TestClient(app).post('/chat',json={'base_url':'http://localhost:31415/v1','messages':[{'role':'user','content':'Hello'}]}).json()=={'reply':'Hello'}

def test_dependency_candidates():
 from dependency import candidates
 items=[dict(selector='#next',label='Next',tag='button',role='',type='button',root='#carousel'),dict(selector='#delete',label='Delete',tag='button',role='',type='button',root='#carousel')]
 assert candidates(items)==[dict(action='click',selector='#next',value='',evidence_selector='#carousel',title='Test Next',observe=True)]
def test_dependency_diff():
 from dependency import changes
 assert changes({'#chart':{'text':'A'}},{'#chart':{'text':'B'}})[0]['fields']==['text']
 assert changes({'#chart':{'text':'A'}},{'#chart':{'text':'A'}})==[]
