const assert = require('assert');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const { runAutotest, runRetestFromScript } = require('../lib/autotest');
const { executeWithRetry } = require('../lib/test-engine');
const { makeAutotestReport } = require('../lib/reports');

function startMockServer(handler) {
  return new Promise(resolve => {
    const server = http.createServer(handler);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, url: `http://127.0.0.1:${addr.port}` });
    });
  });
}

// 1x1 transparent PNG
const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64'
);

async function runTests() {
  const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'pw-agent-test-'));
  const reportsDir = path.join(tmpRoot, 'reports');
  const profilesDir = path.join(tmpRoot, 'profiles');
  fs.mkdirSync(reportsDir, { recursive: true });
  fs.mkdirSync(profilesDir, { recursive: true });

  const results = [];
  const record = (name, ok, detail = '') => {
    results.push({ name, ok, detail });
    console.log(`${ok ? 'PASS' : 'FAIL'} - ${name}${detail ? ` (${detail})` : ''}`);
    if (!ok) throw new Error(`Test failed: ${name} - ${detail}`);
  };

  // Test 1: RetryManager limits (never > 3 attempts, 1 for destructive)
  {
    let count2 = 0;
    const r2 = await executeWithRetry(async () => { count2++; throw new Error('boom'); }, { safety: 'read-only', allowThirdAttempt: false });
    record('RetryManager default max 2 attempts', r2.passed === false && count2 === 2 && r2.retryCount === 1);

    let count3 = 0;
    const r3 = await executeWithRetry(async () => { count3++; throw new Error('boom'); }, { safety: 'read-only', allowThirdAttempt: true });
    record('RetryManager policy max 3 attempts', r3.passed === false && count3 === 3 && r3.retryCount === 2);

    let countDest = 0;
    const rd = await executeWithRetry(async () => { countDest++; throw new Error('boom'); }, { safety: 'destructive', allowThirdAttempt: true });
    record('RetryManager never retries destructive', rd.passed === false && countDest === 1 && rd.retryCount === 0);
  }

  // Test 2: E-commerce site (20 watch items API + images + broken image -> fixed on Run 2)
  let breakImage = true;
  const ecom = await startMockServer((req, res) => {
    if (req.url.startsWith('/api/watches')) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      const products = Array.from({ length: 20 }, (_, i) => ({
        id: i + 1,
        title: `Chrono Watch ${i + 1}`,
        price: `$${100 + i}`,
        image: `/img/watch-${i + 1}.png`
      }));
      return res.end(JSON.stringify({ products }));
    }
    if (req.url.startsWith('/img/')) {
      if (breakImage && req.url === '/img/watch-1.png') {
        res.writeHead(404);
        return res.end('Not found');
      }
      res.writeHead(200, { 'Content-Type': 'image/png' });
      return res.end(TINY_PNG);
    }
    if (req.url === '/deals') {
      res.writeHead(200, { 'Content-Type': 'text/html' });
      return res.end('<html><head><title>Deals - Shop</title></head><body><header><nav><a href="/">Home</a><a href="/deals">Deals</a></nav></header><main><h1>Hot Deals</h1><p>Add to cart and save on electronics.</p></main><footer>Contact Us</footer></body></html>');
    }
    res.writeHead(200, { 'Content-Type': 'text/html' });
    res.end(`<!doctype html><html><head><title>WatchStore E-commerce</title></head><body>
      <header><nav><a href="/">Home</a><a href="/deals">Deals</a></nav></header>
      <main>
        <h1>Featured Watches</h1>
        <form role="search"><input type="search" placeholder="Search products" aria-label="Search products"></form>
        <div id="grid"></div>
      </main>
      <footer>Privacy Policy</footer>
      <script>
        fetch('/api/watches').then(r=>r.json()).then(d=>{
          document.getElementById('grid').innerHTML = d.products.map(p => '<div class="card"><img src="'+p.image+'" alt="'+p.title+'"><h3>'+p.title+'</h3><span>'+p.price+'</span></div>').join('');
        });
      </script>
    </body></html>`);
  });

  try {
    const run1 = await runAutotest(ecom.url, { maxTabs: 2, headless: true, reportsDir, profilesDir });
    const html1 = makeAutotestReport(run1);
    assert(html1.length > 3000, 'Report HTML should render');
    record('E-commerce classification', /e-commerce/i.test(run1.classification.category), run1.classification.category);
    record('E-commerce multi-page discovery', run1.tabs.length >= 2, `${run1.tabs.length} pages`);
    const parity1 = run1.tabs[0].apiParity.find(p => p.apiUrl.includes('/api/watches'));
    record('E-commerce 20-item API parity', parity1 && parity1.apiItemCount === 20 && parity1.visibleInFrontendCount === 20, `broken=${parity1?.brokenImageCount}`);
    record('E-commerce detects broken watch-1.png', run1.issues.activeIssues.some(i => i.lifecycleState === 'NEW'), `active=${run1.issues.activeIssues.length}`);

    // Run 2: fix the broken image and verify historical regression + deduplication
    breakImage = false;
    const run2 = await runAutotest(ecom.url, { maxTabs: 2, headless: true, reportsDir, profilesDir });
    record('E-commerce Run 2 baseline comparison', run2.comparison.hasBaseline === true, run2.comparison.summary);
    record('E-commerce Run 2 test case deduplication', run2.testCases.some(t => t.deduplicated === true));
    record('E-commerce Run 2 resolved broken image issue', run2.issues.resolvedIssues.length >= 1, `resolved=${run2.issues.resolvedIssues.length}`);

    // Pass #2 Multi-Pass Retest from saved JSON automation script + Cross-Check
    record('E-commerce saved JSON automationScript', run2.automationScript && run2.automationScript.steps.length >= 2, `${run2.automationScript?.steps?.length} steps`);
    const retestPass2 = await runRetestFromScript(run2, { headless: true, reportsDir, profilesDir });
    const retestHtml = makeAutotestReport(retestPass2);
    record('E-commerce Multi-Pass Retest Pass #2', retestPass2.passNumber === 2 && retestPass2.testCases.some(tc => tc.crossCheck?.verified), `cases=${retestPass2.testCases.length}`);
    record('Report highlights keywords & includes Re-run button', retestHtml.includes('mark class="kw"') && retestHtml.includes('rerunAutotest'));
  } finally {
    ecom.server.close();
  }

  // Test 3: Educational, Financial, SaaS, and Content websites (single-page fast verification)
  const sites = [
    {
      label: 'Educational',
      expected: /education|school/i,
      html: '<html><head><title>City University Student Portal</title></head><body><header><nav><a href="/">Courses</a></nav></header><main><h1>Student Admission &amp; Roll Number Lookup</h1><input type="search" placeholder="Enter roll number" aria-label="Roll number"><p>Class 10 Mathematics syllabus and course schedule.</p></main><footer>University</footer></body></html>'
    },
    {
      label: 'Financial / Stock Market',
      expected: /stock|financial|banking/i,
      html: '<html><head><title>NSE Stock Market Watchlist</title></head><body><header><nav><a href="/">Market</a></nav></header><main><h1>Stock Ticker &amp; Market Cap</h1><input type="search" placeholder="Search stock symbol" aria-label="Stock symbol"><select aria-label="Time range"><option>1D</option><option>1W</option></select><p>RELIANCE and TCS live market data.</p></main><footer>Market Data</footer></body></html>'
    },
    {
      label: 'SaaS / Dashboard',
      expected: /saas|crm|erp/i,
      html: '<html><head><title>CloudMetrics SaaS Dashboard</title></head><body><header><nav><a href="/">Workspace</a></nav></header><main><h1>Analytics Dashboard &amp; API Keys</h1><canvas width="200" height="80"></canvas><table><tr><th>Metric</th><th>Value</th></tr><tr><td>Active</td><td>42</td></tr></table></main><footer>SaaS</footer></body></html>'
    },
    {
      label: 'Content / News',
      expected: /news|media|business/i,
      html: '<html><head><title>TechDaily Editorial Journal</title></head><body><header><nav><a href="/">Articles</a></nav></header><main><h1>Breaking News &amp; Editorial</h1><article><p>Latest technology podcast and magazine coverage.</p></article></main><footer>Subscribe</footer></body></html>'
    }
  ];

  for (const s of sites) {
    const srv = await startMockServer((_req, res) => {
      res.writeHead(200, { 'Content-Type': 'text/html' });
      res.end(s.html);
    });
    try {
      const run = await runAutotest(srv.url, { maxTabs: 1, headless: true, reportsDir, profilesDir });
      record(`${s.label} website classification & scan`, s.expected.test(run.classification.category) && run.tabs.length === 1, run.classification.category);
    } finally {
      srv.server.close();
    }
  }

  fs.rmSync(tmpRoot, { recursive: true, force: true });
  console.log(`\nALL ${results.length} INTEGRATION TESTS PASSED.`);
}

runTests().catch(err => {
  console.error(err);
  process.exit(1);
});
