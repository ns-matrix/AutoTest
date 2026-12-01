const { askLLM, extractJson } = require('./llm');

const CATEGORIES = [
  'E-commerce',
  'Grocery',
  'Banking',
  'Financial services',
  'Stock market',
  'Educational institutions',
  'School management systems',
  'Healthcare',
  'SaaS applications',
  'CRM',
  'ERP',
  'Travel and booking',
  'News and media',
  'Government portals',
  'Social platforms',
  'Business websites',
  'Other'
];

async function classifyWebsite(page) {
  const signals = await page.evaluate(() => {
    const clean = (v, n = 300) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const metaDesc = document.querySelector('meta[name="description"]')?.getAttribute('content') || '';
    const metaKeywords = document.querySelector('meta[name="keywords"]')?.getAttribute('content') || '';
    const ogType = document.querySelector('meta[property="og:type"]')?.getAttribute('content') || '';
    const navTexts = [...document.querySelectorAll('nav a, header a, [role=tab]')].slice(0, 25).map(el => clean(el.innerText, 40)).filter(Boolean);
    const headings = [...document.querySelectorAll('h1,h2')].slice(0, 12).map(h => clean(h.innerText, 80)).filter(Boolean);
    const textSample = clean(document.body?.innerText, 2200);
    return {
      url: location.href,
      title: document.title,
      metaDesc: clean(metaDesc, 250),
      metaKeywords: clean(metaKeywords, 200),
      ogType,
      navTexts,
      headings,
      textSample,
      formsCount: document.querySelectorAll('form').length,
      tablesCount: document.querySelectorAll('table').length,
      chartsCount: document.querySelectorAll('canvas,svg[class*="chart"],[class*="chart"]').length
    };
  });

  const combined = `${signals.title} ${signals.metaDesc} ${signals.navTexts.join(' ')} ${signals.headings.join(' ')} ${signals.textSample}`.toLowerCase();

  let heuristicCategory = 'Business websites';
  if (/grocery|fresh produce|dairy|milk|vegetables|supermarket|instamart/.test(combined)) heuristicCategory = 'Grocery';
  else if (/add to cart|checkout|shop|products|wishlist|price|\$\d+|₹\d+|e-commerce|store/.test(combined)) heuristicCategory = 'E-commerce';
  else if (/stock|ticker|nifty|sensex|nasdaq|watchlist|portfolio|market cap|reliance|tcs|candlestick/.test(combined)) heuristicCategory = 'Stock market';
  else if (/bank|checking|savings|ifsc|wire transfer|account balance|credit card|loan/.test(combined)) heuristicCategory = 'Banking';
  else if (/roll number|student|admission|syllabus|course|faculty|campus|university|school|grade/.test(combined)) heuristicCategory = /roll number|attendance|timetable/.test(combined) ? 'School management systems' : 'Educational institutions';
  else if (/patient|doctor|clinic|hospital|appointment|pharmacy|diagnosis|medical/.test(combined)) heuristicCategory = 'Healthcare';
  else if (/crm|leads|pipeline|deals|contacts/.test(combined)) heuristicCategory = 'CRM';
  else if (/erp|inventory|procurement|payroll|warehouse/.test(combined)) heuristicCategory = 'ERP';
  else if (/dashboard|workspace|api keys|billing|subscription|analytics|saas|settings/.test(combined)) heuristicCategory = 'SaaS applications';
  else if (/flight|hotel|booking|itinerary|check-in|resort|travel/.test(combined)) heuristicCategory = 'Travel and booking';
  else if (/breaking news|article|editorial|journal|podcast|subscribe|magazine|blog/.test(combined)) heuristicCategory = 'News and media';
  else if (/\.gov|ministry|citizen|municipal|public service|tax portal/.test(combined)) heuristicCategory = 'Government portals';
  else if (/feed|followers|following|post|comment|like|community|profile/.test(combined)) heuristicCategory = 'Social platforms';

  try {
    const llmRes = extractJson(await askLLM([
      { role: 'system', content: 'Classify websites into a category using DOM, metadata, navigation, and text signals. Output valid JSON only.' },
      {
        role: 'user',
        content: `Classify this website into one of: ${CATEGORIES.join(', ')} (or a concise custom category if none fit).
Signals: ${JSON.stringify(signals).slice(0, 5000)}
Heuristic hint: ${heuristicCategory}
Return JSON: {"category":"...","confidence":"high|medium|low","reasoning":"short evidence-based explanation","primaryFeatures":["..."]}`
      }
    ], 0.05));
    return {
      category: llmRes.category || heuristicCategory,
      confidence: llmRes.confidence || 'medium',
      reasoning: llmRes.reasoning || `Classified using DOM & content signals (heuristic: ${heuristicCategory}).`,
      primaryFeatures: Array.isArray(llmRes.primaryFeatures) ? llmRes.primaryFeatures : [],
      signals: { title: signals.title, navTexts: signals.navTexts.slice(0, 10), headings: signals.headings.slice(0, 6) }
    };
  } catch {
    return {
      category: heuristicCategory,
      confidence: 'medium',
      reasoning: `Deterministic DOM/keyword classification based on title, navigation, and page content.`,
      primaryFeatures: signals.navTexts.slice(0, 6),
      signals: { title: signals.title, navTexts: signals.navTexts.slice(0, 10), headings: signals.headings.slice(0, 6) }
    };
  }
}

async function discoverSitemap(page, startOrigin) {
  return page.evaluate(origin => {
    const clean = (v, n = 100) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isVisible = el => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const buildSelector = el => {
      if (el.id) return `#${CSS.escape(el.id)}`;
      const testId = el.getAttribute('data-testid');
      if (testId) return `[data-testid="${testId.replace(/"/g, '\\"')}"]`;
      const href = el.getAttribute('href');
      if (href && el.tagName.toLowerCase() === 'a') return `a[href="${href.replace(/"/g, '\\"')}"]`;
      const parts = [];
      let cur = el;
      while (cur && cur.nodeType === 1 && parts.length < 4) {
        let p = cur.tagName.toLowerCase();
        if (cur.id) { parts.unshift(`#${CSS.escape(cur.id)}`); break; }
        const par = cur.parentElement;
        if (par) {
          const sibs = [...par.children].filter(c => c.tagName === cur.tagName);
          if (sibs.length > 1) p += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
        }
        parts.unshift(p);
        cur = par;
      }
      return parts.join(' > ');
    };

    const sourceGroups = [
      { source: 'tab', query: '[role="tab"], .tab, [data-tab]' },
      { source: 'header-nav', query: 'header a, nav a, nav button, .nav-link' },
      { source: 'sidebar', query: 'aside a, [role="navigation"] a' },
      { source: 'footer', query: 'footer a' },
      { source: 'route-link', query: 'main a[href]' }
    ];

    const seen = new Set();
    const pages = [];
    const now = new Date().toISOString();

    for (const grp of sourceGroups) {
      const els = [...document.querySelectorAll(grp.query)].filter(isVisible);
      for (const el of els) {
        const name = clean(el.innerText || el.getAttribute('aria-label') || el.title, 80);
        if (!name) continue;
        if (/logout|log out|sign out|delete|remove account|unsubscribe/i.test(name)) continue;
        const href = (el.getAttribute('href') || '').trim();
        if (href.startsWith('mailto:') || href.startsWith('tel:') || href.startsWith('javascript:')) continue;

        let resolvedUrl = location.href;
        if (href && !href.startsWith('#')) {
          try {
            const u = new URL(href, location.href);
            if (u.origin !== origin) continue;
            u.pathname = u.pathname.replace(/\/index\.html?$/i, '/') || '/';
            u.hash = '';
            resolvedUrl = u.href;
          } catch { continue; }
        }

        const currentCanon = (() => {
          try {
            const cu = new URL(location.href);
            cu.pathname = cu.pathname.replace(/\/index\.html?$/i, '/') || '/';
            cu.hash = '';
            return cu.href;
          } catch { return location.href; }
        })();
        if (grp.source !== 'tab' && resolvedUrl === currentCanon) continue;

        const dedupeKey = grp.source === 'tab' ? `tab::${name.toLowerCase()}` : `url::${resolvedUrl}`;
        if (seen.has(dedupeKey)) continue;
        seen.add(dedupeKey);

        pages.push({
          name,
          url: resolvedUrl,
          pageCategory: grp.source === 'footer' ? 'Secondary / Info' : 'Primary / Feature',
          navigationSource: grp.source,
          role: el.getAttribute('role') || (el.tagName.toLowerCase() === 'a' ? 'link' : 'button'),
          href,
          selector: buildSelector(el),
          discoveredAt: now,
          explorationStatus: 'queued'
        });
      }
    }
    return pages;
  }, startOrigin);
}

module.exports = { CATEGORIES, classifyWebsite, discoverSitemap };
