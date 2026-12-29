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
RUN = {'id': RID, 'started': '2026-12-23T09:00:00Z',
       'url': 'https://example.test', 'status': 'completed'}
SUMMARY = dict(RUN, stats={'total': 2, 'PASSED': 1, 'FAILED': 1,
                           'INCONCLUSIVE': 0, 'SKIPPED': 0, 'OBSERVED': 0, 'pass_pct': 50},
               coverage={'requests': 2, 'failures': 1, 'observed': 2, 'documented': 0},
               issues=['HTTP or network errors'], missing=[], files={}, navigation={},
               health={'2xx': 1, '5xx': 1}, score=50, media=[],
               cases=[{'id': 'TC-001', 'status': 'PASSED', 'action': 'navigate', 'evidence': []},
                      {'id': 'TC-002', 'status': 'FAILED', 'title': 'Search results',
                       'selector': '#query', 'action': 'search', 'evidence': [],
                       'reason': 'No results'}])
PAGES = {'/': 'index.html', '/dashboard': 'dashboard.html',
         '/client': 'client.html', '/logs': 'logs.html'}

def fixture(route):
    path = urlsplit(route.request.url).path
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
        return route.fulfill(status=200, content_type='text/event-stream', body='data: []\n\n')
    values = {'/health': {'backend': 'online', 'running': 0},
              '/history': [RUN], '/overview/' + RID: SUMMARY, '/activity': [],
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
