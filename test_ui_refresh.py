"""Offline UI smoke test: real Chromium, deterministic local API fixtures.

Run with AUTOTEST_BROWSER=/path/to/chromium python -m unittest test_ui_refresh
Static checks also run without a local Chromium executable.
"""
import json
import os
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent
BASE = 'http://autotest.local'
RID = '0123456789ab'
OLD = '0123456789aa'
NEW = '0123456789ac'
RUN = {'id': RID, 'started': '2026-12-23T09:00:00Z',
       'url': 'https://example.test', 'status': 'completed'}
SUMMARY = dict(RUN, stats={'total': 2, 'PASSED': 1, 'FAILED': 1,
                           'INCONCLUSIVE': 0, 'SKIPPED': 0, 'OBSERVED': 0, 'pass_pct': 50},
               coverage={'requests': 2, 'failures': 1, 'observed': 2, 'documented': 0},
               issues=['HTTP or network errors'], missing=[], files={'Execution report': 'index.html'}, navigation={},
               health={'2xx': 1, '5xx': 1}, score=50, media=[],
               cases=[{'id': 'TC-001', 'status': 'PASSED', 'action': 'navigate', 'evidence': []},
                      {'id': 'TC-002', 'status': 'FAILED', 'title': 'Search results',
                       'selector': '#query', 'action': 'search', 'evidence': [],
                       'reason': 'No results'}])
OLD_RUN=dict(RUN,id=OLD,started='2026-12-22T09:00:00Z')
LOG_EVENTS=[{'seq':i+1,'time':RUN['started'],'run':RID,'case':'TC-002','role':role,'content':content} for i,(role,content) in enumerate([('LLM output','model reply'),('Playwright','click #query'),('Replay','restoring state'),('Result','FAILED no results')])]
PAGES = {'/': 'index.html', '/dashboard': 'dashboard.html',
         '/client': 'client.html', '/logs': 'logs.html'}

def fixture(route):
    path = urlsplit(route.request.url).path
    if path == '/reports/' + RID + '/result.json':
        payload=dict(RUN,atomic=True,workflow=[{'action':'navigate','value':RUN['url']},{'action':'search','selector':'#query','value':'','requires_input':True}],cases=SUMMARY['cases'])
        return route.fulfill(status=200,content_type='application/json',body=json.dumps(payload))
    if path == '/replay/' + RID:
        sent=route.request.post_data_json
        assert sent['allow_interactions'] and sent['inputs']['TC-002']=='new input'
        return route.fulfill(status=200,content_type='application/json',body=json.dumps({'id':NEW}))
    if path == '/status/' + NEW:
        return route.fulfill(status=200,content_type='application/json',body=json.dumps({'status':'completed','current':'completed','total':2,'done':2,'reviewed':2,'cases':SUMMARY['cases']}))
    if path == '/history/compare':
        payload=route.request.post_data_json
        assert set(payload['run_ids'])=={RID,OLD}
        a=dict(RUN,total=2,PASSED=1,FAILED=1,undecided=0,pass_pct=50,duration_ms=150,load_ms=25,api_errors=1,image_errors=0)
        b=dict(a,id=OLD,started=OLD_RUN['started'],PASSED=2,FAILED=0,pass_pct=100)
        result={'url':RUN['url'],'baseline':payload['baseline'],'runs':[b,a],
                'comparisons':[{'run_id':RID,'counts':{'matched':2,'added':0,'not_run':0,'regression':1,'fixed':0,'evidence_changed':0},'delta':{'pass_pct':-50,'duration_ms':0,'api_errors':1,'image_errors':0},
                                'rows':[{'previous_id':'TC-002','current_id':'TC-002','previous':'PASSED','current':'FAILED','kind':'regression','action':'search','selector':'#query','evidence':{'state':'Missing observation'},'previous_reason':'OK','current_reason':'No results'}]}],
                'notes':['Case matching is based on recorded assertions.'],'ai_status':'completed' if payload['ai'] else 'not_requested',
                'ai_summary':'One case regressed.','ai_highlights':['Review TC-002']}
        return route.fulfill(status=200,content_type='application/json',body=json.dumps(result))
    if path == '/reports/' + RID + '/index.html':
        # Deliberately match the old saved report's fixed-width screen CSS.
        return route.fulfill(status=200, content_type='text/html', body="""<!doctype html>
<meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<style>body{font:14px system-ui;max-width:1050px;margin:24px auto;padding:16px}
@media print{body{max-width:1050px;margin:24px auto}}</style>
<h1>Saved QA report</h1><a href="#TC-002">Jump to failed case</a>
<article style="height:1300px"><h2>Execution evidence</h2></article>
<details id="more"><summary>Expand captured evidence</summary><div style="height:600px">Evidence</div></details>
<article id="TC-002" style="height:120px"><h2>Failed case</h2></article>
<footer>End of report</footer>""")
    if path == '/graph-preview':
        graph = {'nodes': [], 'edges': [], 'cases': [], 'plan': [],
                 'summary': dict(nodes=0, controls=0, attempted=0, declared=0, observed=0)}
        return route.fulfill(status=200, content_type='text/html',
                             body=(ROOT / 'graph.html').read_text(encoding='utf8').replace('/*GRAPH_DATA*/', json.dumps(graph)))
    if path in PAGES:
        return route.fulfill(status=200, content_type='text/html', body=(ROOT / PAGES[path]).read_text(encoding='utf8'))
    if path in ('/studio-ui.js', '/studio-ui.css'):
        file = ROOT / path.lstrip('/').replace('-', '_')
        return route.fulfill(status=200, content_type='text/css' if path.endswith('.css') else 'application/javascript',
                             body=file.read_text(encoding='utf8'))
    if path == '/live-events':
        return route.fulfill(status=200, content_type='text/event-stream', body='data: '+json.dumps(LOG_EVENTS)+'\n\n')
    values = {'/health': {'backend': 'online', 'running': 0},
              '/model-health': {'state':'connected','label':'Connected','ms':12}, '/history': [RUN,OLD_RUN], '/overview/' + RID: SUMMARY, '/activity': [],
              '/chat': {'reply': 'OK'}, '/client/send': {'status': 200, 'ms': 5, 'ttfb': 2,
              'time': '12:00:00', 'headers': {}, 'text': '{"ok":true}'}}
    if path in values:
        return route.fulfill(status=200, content_type='application/json', body=json.dumps(values[path]))
    return route.fulfill(status=404, body='Fixture unavailable')

class UIRefreshTest(unittest.TestCase):
    def test_local_assets_and_unique_control_ids(self):
        class Page(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids, self.links = [], []
            def handle_starttag(self, tag, attrs):
                values = dict(attrs)
                if 'id' in values:
                    self.ids.append(values['id'])
                if tag == 'link':
                    self.links.append(values.get('href'))
        for name in (*PAGES.values(), 'graph.html'):
            page = Page()
            page.feed((ROOT / name).read_text(encoding='utf8'))
            self.assertEqual(len(page.ids), len(set(page.ids)), name)
            if name == 'graph.html':
                self.assertNotIn('/studio-ui.css', page.links)
            else:
                self.assertIn('/studio-ui.css', page.links)
        css = (ROOT / 'studio_ui.css').read_text(encoding='utf8')
        self.assertIn('prefers-reduced-motion', css)
        self.assertIn(':focus-visible', css)
        self.assertIn(':disabled', css)
        self.assertIn('.dashboard-page main { width:100%; max-width:none', css)
        self.assertNotIn('height:78vh', (ROOT / 'dashboard.html').read_text(encoding='utf8'))

    @unittest.skipUnless(os.getenv('AUTOTEST_BROWSER'), 'Set AUTOTEST_BROWSER to a Chromium executable')
    def test_auto_health_split_logs_history_and_retest(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'],args=['--no-sandbox'])
            page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce')
            page.route('**/*',fixture)
            page.goto(BASE+'/logs')
            expect(page.locator('#llmState')).to_contain_text('Connected')
            expect(page.locator('#entries')).to_contain_text('model reply')
            expect(page.locator('#entries')).to_contain_text('click #query')
            expect(page.locator('#llmEntries')).to_contain_text('model reply')
            expect(page.locator('#browserEntries')).to_contain_text('click #query')
            page.get_by_role('button',name='Replay',exact=True).click()
            expect(page.locator('#focusedEntries')).to_contain_text('restoring state')
            expect(page.locator('#entries')).to_contain_text('model reply')
            page.goto(BASE+'/dashboard?run='+RID+'&view=historyAnalytics')
            page.get_by_role('button',name='Compare selected runs').click()
            expect(page.locator('.history-report')).to_contain_text('Regression')
            page.get_by_role('button',name='Analyse with AI').click()
            expect(page.locator('.history-ai')).to_contain_text('One case regressed.')
            page.goto(BASE+'/?run='+RID+'&scope=failed')
            expect(page.locator('#reviewPlan')).to_contain_text('Retest baseline')
            page.locator('#reviewPlan input[type=password]').fill('new input')
            play=page.get_by_role('button',name='▶ Retest 2 steps & compare')
            play.click()
            expect(page.locator('#reviewPlan')).to_contain_text('Authorize the recorded interactions first')
            page.locator('#reviewPlan .replay-approval input').check()
            play.click()
            expect(page.locator('#runOverview')).to_contain_text('Open retest comparison')
            expect(page.locator('#runOverview')).to_have_attribute('href','/dashboard?run='+NEW)
            browser.close()

    @unittest.skipUnless(os.getenv('AUTOTEST_BROWSER'), 'Set AUTOTEST_BROWSER to a Chromium executable')
    def test_saved_report_fills_screen_and_expands(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ['AUTOTEST_BROWSER'], args=['--no-sandbox'])
            page = browser.new_page(viewport=dict(width=1920, height=1000), reduced_motion='reduce')
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/*', fixture)
            page.goto(BASE + '/dashboard?run=' + RID + '&view=execution')
            frame = page.locator('#execution iframe')
            expect(frame).to_be_visible()
            child = page.frame_locator('#execution iframe')
            expect(child.get_by_role('heading', name='Saved QA report')).to_be_visible()
            fit = """() => {const f=document.querySelector('#execution iframe'),d=f?.contentDocument;
                 return d?.getElementById('autotest-embedded-screen') &&
                 f.clientHeight>1300 && d.documentElement.scrollHeight<=f.clientHeight+2}"""
            page.wait_for_function(fit)
            self.assertGreater(frame.evaluate('f=>f.clientWidth'), 1800)
            self.assertEqual(frame.evaluate('f=>f.contentWindow.getComputedStyle(f.contentDocument.body).maxWidth'), 'none')
            initial = frame.evaluate('f=>f.clientHeight')
            child.locator('#more summary').click()
            page.wait_for_function("n=>document.querySelector('#execution iframe').clientHeight>n+500", arg=initial)
            child.locator('#more summary').click()
            page.wait_for_function("n=>Math.abs(document.querySelector('#execution iframe').clientHeight-n)<4", arg=initial)
            page.set_viewport_size(dict(width=390,height=800))
            page.wait_for_function(fit)
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
            self.assertLessEqual(frame.evaluate('f=>f.contentDocument.documentElement.scrollWidth'), frame.evaluate('f=>f.clientWidth'))
            child.get_by_role('link',name='Jump to failed case').click()
            page.wait_for_function("window.scrollY>500")
            expect(page.locator('#execution .frame-tools a')).to_have_attribute('href', BASE+'/reports/'+RID+'/index.html#TC-002')
            page.locator('[data-page=overview]').click()
            page.locator('[data-page=execution]').click()
            page.wait_for_function(fit)
            self.assertEqual(errors, [])
            browser.close()

    @unittest.skipUnless(os.getenv('AUTOTEST_BROWSER'), 'Set AUTOTEST_BROWSER to a Chromium executable')
    def test_responsive_navigation_and_states(self):
        with sync_playwright() as pw:
            launch = {'args': ['--no-sandbox']}
            if os.getenv('AUTOTEST_BROWSER'):
                launch['executable_path'] = os.environ['AUTOTEST_BROWSER']
            browser = pw.chromium.launch(**launch)
            page = browser.new_page(reduced_motion='reduce')
            page.route('**/*', fixture)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            for width in (1440, 768, 320):
                page.set_viewport_size({'width': width, 'height': 900})
                page.goto(BASE + '/')
                expect(page.locator('#backendState')).to_contain_text('online')
                expect(page.locator('[data-view="0"]')).to_have_attribute('aria-pressed', 'true')
                for tab, panel in ((4, 'pilot'), (5, 'studioSetup'), (1, 'playground'),
                                   (2, 'activity'), (3, 'historyPanel'), (0, 'workspace')):
                    page.locator(f'[data-view="{tab}"]').click()
                    expect(page.locator('#' + panel)).to_be_visible()
                    expect(page.locator(f'[data-view="{tab}"]')).to_have_attribute('aria-pressed', 'true')
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width, (width, panel))
                for mode in ('website', 'manual', 'selector'):
                    page.locator(f'[data-mode="{mode}"]').click()
                    expect(page.locator(f'[data-mode="{mode}"]')).to_have_attribute('aria-pressed', 'true')
                page.locator('#u').focus()
                page.keyboard.press('Tab')
                self.assertEqual(page.evaluate("getComputedStyle(document.activeElement).outlineStyle"), 'solid')
                self.assertEqual(page.evaluate("getComputedStyle(document.querySelector('.footer-actions .primary')).transitionDuration"), '0s')
                page.goto(BASE + '/dashboard')
                expect(page.locator('#content')).to_be_visible()
                for tab in ('overview', 'cases', 'apis', 'images', 'files', 'logs'):
                    page.locator('[data-page=' + tab + ']').click()
                    expect(page.locator('#' + tab)).to_be_visible()
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width, (width, tab))
                page.locator('[data-page=overview]').click()
                page.get_by_role('button', name='Review failures').click()
                expect(page.locator('#results .case')).to_have_count(1)
                expect(page.locator('#results')).to_contain_text('TC-002')
                page.goto(BASE + '/client')
                page.locator('#url').fill('https://example.test/api')
                page.locator('#send').click()
                expect(page.locator('#status')).to_contain_text('HTTP 200')
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width, 'client')
                page.goto(BASE + '/logs')
                page.get_by_role('button', name='Errors', exact=True).click()
                expect(page.get_by_role('button', name='Errors', exact=True)).to_have_attribute('aria-pressed', 'true')
                page.locator('#pause').click()
                expect(page.locator('#pause')).to_have_text('Resume')
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width, 'logs')
                page.goto(BASE + '/graph-preview')
                page.get_by_role('button', name='Test plan', exact=True).click()
                expect(page.get_by_role('button', name='Test plan', exact=True)).to_have_attribute('aria-pressed', 'true')
                self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width, 'graph')
            self.assertEqual(errors, [])
            browser.close()

if __name__ == '__main__':
    unittest.main()
