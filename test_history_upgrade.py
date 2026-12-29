"""Deterministic regression tests for health, replay preparation and multi-run analytics."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from history_analytics import compare_history, ai_facts
from model_health import probe
from workflow import resolve_replay, metrics

class HistoryUpgradeTests(unittest.TestCase):
    def test_multi_run_alignment_and_ai_redaction(self):
        def case(id,selector,status,rows=None,expected='Visible'):
            c={'id':id,'action':'click','selector':selector,'status':status,'expected':expected,
               'reason':'secret-page-reason','duration_ms':40}
            if rows is not None:c['data']={'selector':selector,'kind':'rows','rows':rows,'count':len(rows),'headers':[]}
            return c
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            ids=['000000000001','000000000002','000000000003']
            cases=[
                [case('TC-001','#private', 'FAILED',['secret-row']),case('TC-002','#gone','PASSED'),case('TC-003','#broken','PASSED')],
                [case('TC-008','#private', 'PASSED',['new-row']),case('TC-009','#broken','FAILED'),case('TC-010','#new','PASSED')],
                [case('TC-011','#private','INCONCLUSIVE'),case('TC-012','#broken','PASSED')]]
            for i,(rid,items) in enumerate(zip(ids,cases)):
                directory=root/rid;directory.mkdir()
                (directory/'result.json').write_text(json.dumps({'url':'https://private.example/','started':f'2026-12-2{i}T09:00:00Z','status':'completed','cases':items,'duration_ms':100+i}),encoding='utf8')
            report=compare_history(root,ids,ids[0])
            self.assertEqual(len(report['comparisons']),2)
            counts=report['comparisons'][0]['counts']
            self.assertEqual((counts['matched'],counts['fixed'],counts['regression'],counts['not_run'],counts['added'],counts['evidence_changed']),(2,1,1,1,1,1))
            self.assertEqual(report['runs'][0]['pass_pct'],66.7)
            self.assertIsNone(report['runs'][0]['api_errors'])
            facts=json.dumps(ai_facts(report))
            for value in ('private.example','#private','secret-row','secret-page-reason','new-row'):
                self.assertNotIn(value,facts)
            self.assertIn('TC-008',facts)
            with self.assertRaises(ValueError):compare_history(root,[ids[0],ids[0]],ids[0])
            with self.assertRaises(ValueError):compare_history(root,[ids[0],'../bad'],ids[0])
    def test_replay_prefix_fresh_values_and_authorization(self):
        old=dict(atomic=True,workflow=[
            {'action':'navigate','value':'https://example.test/','requires_url':True},
            {'action':'fill','selector':'#query','value':'','requires_input':True},
            {'action':'click','selector':'#submit'},
            {'action':'visible','selector':'#other'}],
            cases=[{'id':f'TC-{i+1:03}','status':status} for i,status in enumerate(('PASSED','PASSED','FAILED','PASSED'))])
        data={'TC-001':'https://example.test/?fresh=1','TC-002':''}
        with self.assertRaises(HTTPException):
            resolve_replay(old,'failed',data,'',False)
        with self.assertRaises(HTTPException):
            resolve_replay(old,'failed',{'TC-001':'https://evil.test/?x=1','TC-002':'fresh'},'',True)
        with self.assertRaises(HTTPException):
            resolve_replay(old,'failed',{'TC-001':data['TC-001']},'',True)
        plan,targets=resolve_replay(old,'failed',data,'',True)
        self.assertEqual(targets,['TC-003'])
        self.assertEqual(len(plan),3)
        self.assertEqual(plan[0]['value'],data['TC-001'])
        self.assertEqual(plan[1]['value'],'')
        self.assertEqual(old['workflow'][0]['value'],'https://example.test/')
        self.assertEqual(metrics({'cases':old['cases'][:2],'targets':['TC-003']})['target_results'],{'TC-003':'NOT RUN'})
    def test_model_health_real_response_and_errors(self):
        cfg=SimpleNamespace(base_url='http://127.0.0.1:31415/v1',model='auto',api_key='secret-key')
        def transport(req):
            self.assertEqual(req.url.path,'/v1/chat/completions')
            self.assertEqual(req.headers['Authorization'],'Bearer secret-key')
            self.assertEqual(json.loads(req.content)['max_tokens'],32)
            return httpx.Response(200,json={'choices':[{'message':{'content':'OK'}}]})
        result=asyncio.run(probe(cfg,httpx.MockTransport(transport)))
        self.assertEqual(result['state'],'connected')
        self.assertNotIn('secret-key',json.dumps(result))
        denied=asyncio.run(probe(cfg,httpx.MockTransport(lambda _:httpx.Response(401))))
        self.assertEqual(denied['label'],'Authentication required')
        empty=asyncio.run(probe(cfg,httpx.MockTransport(lambda _:httpx.Response(200,json={'choices':[{'message':{'content':''}}]}))))
        self.assertEqual(empty['state'],'degraded')
        blocked=SimpleNamespace(base_url='https://external.example/v1',model='auto',api_key='')
        with patch.dict('os.environ',{'AUTOTEST_OFFLINE':'1','AUTOTEST_HOSTS':''}):
            self.assertEqual(asyncio.run(probe(blocked))['state'],'error')

if __name__=='__main__':
    unittest.main()
