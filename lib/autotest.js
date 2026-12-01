const fs = require('fs');
const path = require('path');
const { firefox } = require('playwright');
const {
  stamp,
  capture,
  resolveLocator,
  attachNetworkAndErrorListeners
} = require('./browser-helpers');
const { classifyWebsite, discoverSitemap } = require('./discovery');
const { analyzeSections, discoverInteractiveElements, analyzeMediaAssets } = require('./inspector');
const { executeWithRetry, runPageFunctionalTests } = require('./test-engine');
const {
  ensureStore,
  saveStore,
  normalizeWebsiteId,
  upsertWebsite,
  upsertTestCases,
  recordExecution,
  getPreviousExecution,
  getLatestHumanRun
} = require('./store');
const {
  trackIssues,
  extractVerifiedIssues,
  compareWithHistory,
  generateMeaningfulObservations
} = require('./intelligence');

async function discoverTabsAndNav(page, startOrigin) {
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

    const candidates = [
      ...document.querySelectorAll('[role="tab"], nav a, nav button, header a, .nav-link, .tab, [data-tab], aside a')
    ].filter(isVisible);

    const seen = new Set();
    const tabs = [];
    for (const el of candidates) {
      const text = clean(el.innerText || el.getAttribute('aria-label') || el.title, 80);
      if (!text) continue;
      if (/logout|log out|sign out|delete|remove account/i.test(text)) continue;
      const href = el.getAttribute('href') || '';
      if (href.startsWith('mailto:') || href.startsWith('tel:') || href.startsWith('javascript:')) continue;
      if (href && /^https?:\/\//i.test(href)) {
        try {
          if (new URL(href).origin !== origin) continue;
        } catch { continue; }
      }
      const key = `${text.toLowerCase()}::${href}`;
      if (seen.has(key)) continue;
      seen.add(key);
      tabs.push({
        label: text,
        role: el.getAttribute('role') || (el.tagName.toLowerCase() === 'a' ? 'link' : 'button'),
        href,
        selector: buildSelector(el),
        isSelected: el.getAttribute('aria-selected') === 'true' || el.classList.contains('active')
      });
    }
    return tabs;
  }, startOrigin);
}

/**
 * Scans all elements currently visible inside the active viewport slice.
 */
async function scanCurrentViewport(page) {
  return page.evaluate(() => {
    const clean = (v, n = 120) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const inViewport = el => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      return r.bottom > 0 && r.top < window.innerHeight && r.right > 0 && r.left < window.innerWidth;
    };
    const keyOf = (tag, text, extra) => `${tag}::${text}::${extra}`;

    const buttons = [...document.querySelectorAll('button,[role=button],input[type=button],input[type=submit]')].filter(inViewport).map(el => ({
      key: keyOf('btn', clean(el.innerText || el.value || el.getAttribute('aria-label'), 60), el.id || ''),
      text: clean(el.innerText || el.value || el.getAttribute('aria-label') || el.title, 80) || '(unlabeled)',
      disabled: !!el.disabled,
      role: el.getAttribute('role') || el.tagName.toLowerCase()
    }));

    const links = [...document.querySelectorAll('a')].filter(inViewport).map(el => {
      const href = el.getAttribute('href') || '';
      const text = clean(el.innerText || el.getAttribute('aria-label') || el.title, 80) || '(no text)';
      return {
        key: keyOf('a', text, href),
        text,
        href,
        suspicious: !href || href === '#' || href.startsWith('javascript:void')
      };
    });

    const optionsAndInputs = [...document.querySelectorAll('select,input,textarea,[role=option],[role=checkbox],[role=radio],[role=switch]')].filter(inViewport).map(el => {
      const tag = el.tagName.toLowerCase();
      const type = el.getAttribute('type') || tag;
      const label = clean(el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('name') || el.innerText, 70);
      const optionList = tag === 'select' ? [...el.options].slice(0, 20).map(o => clean(o.text || o.value, 50)) : undefined;
      return {
        key: keyOf(tag, label, type),
        tag,
        type,
        label: label || '(unlabeled)',
        disabled: !!el.disabled,
        options: optionList
      };
    });

    const images = [...document.querySelectorAll('img')].filter(inViewport).map(img => {
      const src = clean(img.currentSrc || img.getAttribute('src') || '(no src)', 220);
      const broken = !img.complete || img.naturalWidth === 0;
      return {
        key: keyOf('img', src, ''),
        src,
        alt: clean(img.getAttribute('alt'), 80),
        naturalSize: `${img.naturalWidth}x${img.naturalHeight}`,
        renderedSize: `${Math.round(img.getBoundingClientRect().width)}x${Math.round(img.getBoundingClientRect().height)}`,
        broken
      };
    });

    const media = [...document.querySelectorAll('video,audio,iframe,svg,canvas')].filter(inViewport).map(el => {
      const tag = el.tagName.toLowerCase();
      const src = clean(el.currentSrc || el.getAttribute?.('src') || '', 180);
      let broken = false;
      let status = 'ok';
      if (tag === 'video' || tag === 'audio') {
        if (el.error) { broken = true; status = `MediaError ${el.error.code}`; }
        else if (!src && !el.querySelector('source')) { broken = true; status = 'missing source'; }
      } else if (tag === 'iframe' && !src && !el.getAttribute('srcdoc')) {
        broken = true; status = 'empty iframe';
      }
      return {
        key: keyOf(tag, src || el.id || tag, Math.round(el.getBoundingClientRect().top)),
        tag,
        src: src || '(inline)',
        status,
        broken
      };
    });

    return { buttons, links, optionsAndInputs, images, media };
  });
}

async function scrollAndScanViewportByViewport(page, dir, tabIndex, updateStatus) {
  const dims = await page.evaluate(() => ({
    scrollHeight: document.documentElement.scrollHeight,
    innerHeight: window.innerHeight
  }));
  const stepSize = Math.max(350, Math.floor(dims.innerHeight * 0.78));
  const positions = [0];
  let y = stepSize;
  while (y < dims.scrollHeight - dims.innerHeight + 80 && positions.length < 25) {
    positions.push(y);
    y += stepSize;
  }
  if (dims.scrollHeight > dims.innerHeight && positions[positions.length - 1] < dims.scrollHeight - dims.innerHeight) {
    positions.push(dims.scrollHeight);
  }

  const screenshots = [];
  const slices = [];
  const inventory = {
    buttons: new Map(),
    links: new Map(),
    optionsAndInputs: new Map(),
    images: new Map(),
    media: new Map()
  };

  const midIdx = Math.floor(positions.length / 2);
  for (let i = 0; i < positions.length; i++) {
    const pos = positions[i];
    await page.evaluate(top => window.scrollTo({ top, behavior: 'instant' }), pos);
    await page.waitForTimeout(420);

    const vp = await scanCurrentViewport(page);
    vp.buttons.forEach(x => inventory.buttons.set(x.key, x));
    vp.links.forEach(x => inventory.links.set(x.key, x));
    vp.optionsAndInputs.forEach(x => inventory.optionsAndInputs.set(x.key, x));
    vp.images.forEach(x => inventory.images.set(x.key, x));
    vp.media.forEach(x => inventory.media.set(x.key, x));

    slices.push({
      slice: i + 1,
      scrollY: pos,
      buttons: vp.buttons.length,
      links: vp.links.length,
      optionsAndInputs: vp.optionsAndInputs.length,
      images: vp.images.length,
      media: vp.media.length
    });

    if (i === 0 || (positions.length > 2 && i === midIdx) || i === positions.length - 1) {
      const label = i === 0 ? 'top' : i === positions.length - 1 ? 'bottom' : 'mid';
      const cap = await capture(page, dir, `tab-${tabIndex}-${label}`, 'scan');
      if (cap.screenshot) screenshots.push({ position: label, scrollY: pos, file: cap.screenshot });
    }
    if (updateStatus) updateStatus(`Tab ${tabIndex}: scanning viewport ${i + 1}/${positions.length}`);
  }
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await page.waitForTimeout(250);

  return {
    totalScrollSteps: positions.length,
    maxScrollHeight: dims.scrollHeight,
    screenshots,
    slices,
    inventory: {
      buttons: [...inventory.buttons.values()],
      links: [...inventory.links.values()],
      optionsAndInputs: [...inventory.optionsAndInputs.values()],
      images: [...inventory.images.values()],
      media: [...inventory.media.values()]
    }
  };
}

/**
 * Collects BOM (Browser Object Model), DOM structure/accessibility, and WPT-style Performance & Web Vitals.
 */
async function collectBomDomWptMetrics(page) {
  const browserMetrics = await page.evaluate(() => {
    const nav = performance.getEntriesByType('navigation')[0];
    const paints = performance.getEntriesByType('paint');
    const lcpEntries = performance.getEntriesByType('largest-contentful-paint');
    const resources = performance.getEntriesByType('resource');

    const fp = paints.find(p => p.name === 'first-paint');
    const fcp = paints.find(p => p.name === 'first-contentful-paint');
    const lcp = lcpEntries.length ? lcpEntries[lcpEntries.length - 1] : null;

    const byType = {};
    let totalTransferBytes = 0;
    for (const r of resources) {
      const t = r.initiatorType || 'other';
      byType[t] = (byType[t] || 0) + 1;
      totalTransferBytes += r.transferSize || 0;
    }
    const slowestResources = [...resources]
      .sort((a, b) => (b.duration || 0) - (a.duration || 0))
      .slice(0, 5)
      .map(r => ({
        name: String(r.name || '').slice(0, 120),
        type: r.initiatorType || 'other',
        durationMs: Math.round(r.duration || 0),
        sizeKB: Math.round((r.transferSize || 0) / 1024)
      }));

    const headings = {};
    for (let h = 1; h <= 6; h++) {
      headings[`h${h}`] = document.querySelectorAll(`h${h}`).length;
    }

    return {
      bom: {
        userAgent: navigator.userAgent,
        language: navigator.language,
        onLine: navigator.onLine,
        cookieEnabled: navigator.cookieEnabled,
        viewport: `${window.innerWidth}x${window.innerHeight}`,
        screen: `${window.screen?.width || 0}x${window.screen?.height || 0}`,
        devicePixelRatio: window.devicePixelRatio || 1,
        historyLength: window.history.length,
        visibilityState: document.visibilityState
      },
      dom: {
        totalNodes: document.querySelectorAll('*').length,
        landmarks: {
          header: document.querySelectorAll('header,[role=banner]').length,
          nav: document.querySelectorAll('nav,[role=navigation]').length,
          main: document.querySelectorAll('main,[role=main]').length,
          footer: document.querySelectorAll('footer,[role=contentinfo]').length
        },
        headings,
        missingH1: headings.h1 === 0,
        ariaElements: document.querySelectorAll('[aria-label],[aria-labelledby],[role]').length,
        formsCount: document.querySelectorAll('form').length,
        horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 4,
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth
      },
      wpt: {
        navigation: nav ? {
          dnsMs: Math.round(nav.domainLookupEnd - nav.domainLookupStart),
          tcpMs: Math.round(nav.connectEnd - nav.connectStart),
          ttfbMs: Math.round(nav.responseStart - nav.requestStart),
          domContentLoadedMs: Math.round(nav.domContentLoadedEventEnd - nav.startTime),
          loadEventMs: Math.round(nav.loadEventEnd - nav.startTime),
          transferSizeKB: Math.round((nav.transferSize || 0) / 1024)
        } : null,
        paint: {
          firstPaintMs: fp ? Math.round(fp.startTime) : null,
          firstContentfulPaintMs: fcp ? Math.round(fcp.startTime) : null,
          lcpMs: lcp ? Math.round(lcp.startTime) : null
        },
        resources: {
          totalCount: resources.length,
          totalTransferKB: Math.round(totalTransferBytes / 1024),
          byType,
          slowestResources
        }
      }
    };
  });

  let a11yNodeCount = 0;
  let a11yRoles = {};
  try {
    // Playwright's accessibility snapshot API (works in both old and new versions)
    const snapFn = page.accessibility?.snapshot?.bind(page.accessibility);
    if (typeof snapFn === 'function') {
      const tree = await snapFn({ interestingOnly: true });
      const walk = n => {
        if (!n) return;
        a11yNodeCount++;
        if (n.role) a11yRoles[n.role] = (a11yRoles[n.role] || 0) + 1;
        (n.children || []).forEach(walk);
      };
      walk(tree);
    }
  } catch {}
  browserMetrics.dom.accessibilityTreeNodes = a11yNodeCount;
  browserMetrics.dom.accessibilityRoles = a11yRoles;
  return browserMetrics;
}

async function detectAndFillFormsWithLLM(page, dir, tabIndex) {
  const inputs = await page.evaluate(() => {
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
      const name = el.getAttribute('name');
      const tag = el.tagName.toLowerCase();
      if (name) return `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
      const ph = el.getAttribute('placeholder');
      if (ph) return `${tag}[placeholder="${ph.replace(/"/g, '\\"')}"]`;
      return '';
    };

    const all = [...document.querySelectorAll('input,textarea,select')].filter(el => {
      if (!isVisible(el) || el.disabled || el.readOnly) return false;
      const t = (el.getAttribute('type') || 'text').toLowerCase();
      if (['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image', 'checkbox', 'radio'].includes(t)) return false;
      const sig = `${el.name || ''} ${el.id || ''} ${el.getAttribute('aria-label') || ''} ${el.getAttribute('placeholder') || ''}`;
      if (/password|passwd|pwd|secret|token|cvv|cvc|ssn|pin|credit|card/i.test(sig)) return false;
      return true;
    });

    return all.slice(0, 6).map((el, idx) => {
      const tag = el.tagName.toLowerCase();
      const labelEl = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : el.closest('label');
      const options = tag === 'select' ? [...el.options].slice(0, 12).map(o => clean(o.text || o.value, 60)) : undefined;
      return {
        idx,
        tag,
        type: (el.getAttribute('type') || 'text').toLowerCase(),
        name: clean(el.getAttribute('name'), 60),
        placeholder: clean(el.getAttribute('placeholder'), 80),
        ariaLabel: clean(el.getAttribute('aria-label'), 80),
        label: clean(labelEl?.innerText, 80),
        selector: buildSelector(el),
        currentValue: clean(el.value, 60),
        options
      };
    }).filter(x => x.selector || x.placeholder || x.ariaLabel || x.label);
  });

  if (!inputs.length) return { tested: false, reason: 'No fillable non-sensitive inputs found on this tab.', interactions: [] };

  const snap = await snapshot(page);
  const prompt = `You are a QA automation agent filling safe test data into web forms/search boxes during an automated website scan.
Page title: ${snap.title}
Page URL: ${snap.url}
Page text excerpt: ${snap.text.slice(0, 1500)}
Detected inputs: ${JSON.stringify(inputs)}
Generate safe, realistic test values for these inputs (e.g. a relevant search term for search boxes, sample text/email/number for forms). Never use destructive payloads.
Also indicate whether pressing Enter on a search input or clicking a safe Search/Filter button should be done (set "submitSearch": true ONLY if it is a safe search/filter input, never for checkout/payment/delete/signup).
Return JSON only: {"values":[{"idx":0,"value":"..."}],"submitSearch":false}`;

  let plan;
  try {
    plan = extractJson(await askLLM([
      { role: 'system', content: 'Output valid JSON only with safe QA test input values.' },
      { role: 'user', content: prompt }
    ], 0.2));
  } catch (err) {
    return { tested: false, reason: `LLM input generation failed: ${err.message}`, interactions: [] };
  }

  const interactions = [];
  const beforeCap = await capture(page, dir, `tab-${tabIndex}-form`, 'before');
  for (const item of (plan.values || [])) {
    const inp = inputs.find(x => x.idx === item.idx);
    if (!inp || item.value === undefined || item.value === null) continue;
    const target = inp.selector
      ? { selector: inp.selector }
      : inp.placeholder
        ? { placeholder: inp.placeholder }
        : inp.label
          ? { label: inp.label }
          : { role: 'textbox', name: inp.ariaLabel };
    try {
      const loc = await resolveLocator(page, target);
      if (inp.tag === 'select') {
        try { await loc.selectOption(String(item.value), { timeout: 6000 }); }
        catch { await loc.selectOption({ label: String(item.value) }, { timeout: 6000 }); }
      } else {
        await loc.fill(String(item.value), { timeout: 6000 });
      }
      interactions.push({ field: inp.label || inp.placeholder || inp.ariaLabel || inp.name || inp.selector, value: String(item.value), outcome: 'filled' });
      if (plan.submitSearch && (inp.type === 'search' || /search|filter|query/i.test(`${inp.placeholder} ${inp.ariaLabel} ${inp.name} ${inp.label}`))) {
        await loc.press('Enter', { timeout: 5000 }).catch(() => {});
        await page.waitForTimeout(900);
        interactions[interactions.length - 1].submitted = true;
      }
    } catch (err) {
      interactions.push({ field: inp.label || inp.placeholder || inp.selector, value: String(item.value), outcome: 'failed', error: err.message });
    }
  }
  await page.waitForTimeout(600);
  const afterCap = await capture(page, dir, `tab-${tabIndex}-form`, 'after');

  return {
    tested: interactions.length > 0,
    beforeScreenshot: beforeCap.screenshot,
    afterScreenshot: afterCap.screenshot,
    interactions
  };
}

/**
 * Compares JSON API items (words/titles + image URLs) against visible frontend DOM & image HTTP responses.
 */
async function verifyApiVsFrontendParity(page, tabNetworkEvents, assetRequests = []) {
  const apiEvents = tabNetworkEvents.filter(n => n.apiData && n.apiData.totalCount > 0);
  if (!apiEvents.length) return [];

  const uiData = await page.evaluate(() => {
    const walker = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT);
    const chunks = [];
    let node;
    while ((node = walker.nextNode())) {
      const el = node.parentElement;
      if (!el) continue;
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') continue;
      const txt = node.nodeValue.replace(/\s+/g, ' ').trim();
      if (txt) chunks.push(txt);
    }
    const imgs = [...document.querySelectorAll('img')].map(img => ({
      src: img.currentSrc || img.getAttribute('src') || '',
      alt: img.getAttribute('alt') || '',
      ok: img.complete && img.naturalWidth > 0
    }));
    return { visibleText: chunks.join('\n').toLowerCase(), imgs };
  });

  const assetStatusMap = new Map();
  for (const a of assetRequests) {
    assetStatusMap.set(a.url, a);
  }

  return apiEvents.map(ev => {
    const { arrayPath, totalCount, items } = ev.apiData;
    const checkedItems = items.filter(it => (it.tokens && it.tokens.length > 0) || (it.imageUrls && it.imageUrls.length > 0));
    const missingItems = [];
    const itemComparisons = [];
    let visibleTextCount = 0;
    let imageMatchedCount = 0;
    let brokenImageCount = 0;

    for (const it of checkedItems) {
      const matchedToken = (it.tokens || []).find(tok => uiData.visibleText.includes(tok.toLowerCase()));
      const textMatched = !!matchedToken;
      if (textMatched) visibleTextCount++;

      let imageStatus = 'none_in_api';
      let matchedImageUrl = '';
      if (it.imageUrls && it.imageUrls.length > 0) {
        const apiImg = it.imageUrls[0];
        const imgBase = apiImg.split('?')[0].split('/').pop();
        const domImg = uiData.imgs.find(di => di.src === apiImg || (imgBase && di.src.includes(imgBase)));
        const netAsset = assetStatusMap.get(apiImg) || [...assetStatusMap.values()].find(a => imgBase && a.url.includes(imgBase));
        if (domImg) {
          matchedImageUrl = domImg.src;
          if (domImg.ok && (!netAsset || netAsset.ok)) {
            imageStatus = 'valid_and_visible';
            imageMatchedCount++;
          } else {
            imageStatus = `broken_image(http:${netAsset?.status ?? '?'})`;
            brokenImageCount++;
          }
        } else if (netAsset && !netAsset.ok) {
          imageStatus = `api_image_http_${netAsset.status}`;
          brokenImageCount++;
        } else {
          imageStatus = 'not_rendered_in_ui';
        }
      }

      if (!textMatched) {
        missingItems.push({ index: it.index, sampleTokens: it.tokens, imageUrls: it.imageUrls });
      }

      if (itemComparisons.length < 30) {
        itemComparisons.push({
          index: it.index + 1,
          apiText: it.primaryText || (it.tokens || [])[0] || '(no text)',
          apiImage: (it.imageUrls || [])[0] || '',
          textMatched,
          matchedToken: matchedToken || '',
          imageStatus,
          matchedImageUrl
        });
      }
    }

    let parityStatus = 'ALL_VISIBLE';
    if (ev.responseStatus >= 400) parityStatus = 'HTTP_ERROR';
    else if (checkedItems.length === 0) parityStatus = 'UNVERIFIABLE';
    else if (visibleTextCount === 0) parityStatus = 'NONE_VISIBLE';
    else if (visibleTextCount < checkedItems.length || brokenImageCount > 0) parityStatus = 'PARTIAL_OR_BROKEN';

    return {
      apiUrl: ev.target,
      fullUrl: ev.url,
      httpStatus: ev.responseStatus,
      arrayPath,
      apiItemCount: totalCount,
      checkedItemCount: checkedItems.length,
      visibleInFrontendCount: visibleTextCount,
      imageMatchedCount,
      brokenImageCount,
      missingCount: missingItems.length,
      missingSamples: missingItems.slice(0, 20),
      itemComparisons,
      parityStatus
    };
  });
}

async function runAutotest(url, options = {}) {
  let parsed;
  try { parsed = new URL(url); } catch { throw new Error('Enter a valid URL including https://'); }
  if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Only HTTP and HTTPS websites are allowed.');

  const maxTabs = Math.max(1, Math.min(Number(options.maxTabs || 10), 25));
  const allowThirdAttempt = !!options.allowThirdAttempt;
  const id = `autotest-${new Date().toISOString().replace(/[:.]/g, '-')}-${parsed.hostname.replace(/[^a-z0-9-_]/gi, '-').slice(0, 40)}`;
  const dir = path.join(options.reportsDir, id);
  const profileDir = path.join(options.profilesDir, id);
  fs.mkdirSync(dir, { recursive: true });
  fs.mkdirSync(profileDir, { recursive: true });
  fs.mkdirSync(path.join(dir, 'video-autotest'), { recursive: true });

  const s = {
    id,
    mode: 'autotest',
    websiteId: normalizeWebsiteId(url),
    dir,
    profileDir,
    startUrl: url,
    phase: 'autotesting',
    status: 'Launching Firefox for Autonomous Website Testing',
    startedAt: stamp(),
    classification: null,
    sitemap: [],
    tabs: [],
    testCases: [],
    issues: { activeIssues: [], resolvedIssues: [] },
    comparison: null,
    networkEvents: [],
    assetRequests: [],
    consoleErrors: [],
    pageErrors: [],
    pendingNetwork: new Map(),
    liveProgress: {
      currentPage: url,
      currentSection: 'Initializing',
      currentAction: 'Launching browser',
      currentElement: '',
      currentApi: '',
      latestScreenshot: null,
      pagesDiscovered: 1,
      pagesCompleted: 0,
      passed: 0,
      failed: 0
    }
  };
  if (options.onSessionInit) options.onSessionInit(s);

  const context = await firefox.launchPersistentContext(profileDir, {
    headless: !!options.headless,
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: path.join(dir, 'video-autotest'), size: { width: 1920, height: 1080 } },
    acceptDownloads: true
  });
  s.browserContext = context;

  const attach = p => attachNetworkAndErrorListeners(p, s, { maxNetworkEvents: 350, captureJsonBodies: true });
  const page = context.pages()[0] || (await context.newPage());
  attach(page);
  context.on('page', newPage => { attach(newPage); });

  try {
    s.status = `Opening ${url}`;
    s.liveProgress.currentAction = `Navigating to ${url}`;
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.waitForTimeout(1100);
    await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {});

    s.status = 'Classifying website & discovering sitemap';
    s.liveProgress.currentAction = 'Classifying website category';
    const effectiveOrigin = (() => { try { return new URL(page.url()).origin; } catch { return parsed.origin; } })();
    s.classification = await classifyWebsite(page);
    const sitemapEntries = await discoverSitemap(page, effectiveOrigin);
    s.sitemap = [
      {
        name: 'Landing Page',
        url: page.url(),
        pageCategory: 'Landing',
        navigationSource: 'entry',
        discoveredAt: stamp(),
        explorationStatus: 'queued'
      },
      ...sitemapEntries
    ];
    s.liveProgress.pagesDiscovered = s.sitemap.length;

    const canonUrl = u => {
      try {
        const parsedU = new URL(u);
        parsedU.pathname = parsedU.pathname.replace(/\/index\.html?$/i, '/') || '/';
        parsedU.hash = '';
        return parsedU.href;
      } catch { return String(u || '').split('#')[0]; }
    };

    const visitedKeys = new Set();
    const rawTestCases = [];
    const scriptSteps = [];
    const queue = s.sitemap.slice(0, maxTabs);

    for (let i = 0; i < queue.length; i++) {
      const target = queue[i];
      const stepNum = i + 1;
      const visitKey = target.navigationSource === 'tab' ? `tab::${target.name.toLowerCase()}` : `url::${canonUrl(target.url)}`;
      if (visitedKeys.has(visitKey)) continue;
      visitedKeys.add(visitKey);

      const netStartIdx = s.networkEvents.length;
      const assetStartIdx = s.assetRequests.length;
      const consoleStartIdx = s.consoleErrors.length;
      const pageErrStartIdx = s.pageErrors.length;

      s.status = `Testing page ${stepNum}/${queue.length}: ${target.name}`;
      s.liveProgress.currentPage = target.url;
      s.liveProgress.currentSection = 'Navigation';
      s.liveProgress.currentAction = `Opening ${target.name}`;
      s.liveProgress.currentElement = target.name;

      let navError = null;
      let navRetryCount = 0;
      if (i > 0) {
        const navRes = await executeWithRetry(async () => {
          if (target.selector || target.role) {
            try {
              const loc = await resolveLocator(page, target.selector ? { selector: target.selector } : { role: target.role, name: target.name });
              await loc.click({ timeout: 9000 });
              await page.waitForTimeout(800);
              await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});
              return;
            } catch (clickErr) {
              if (!target.href || target.href.startsWith('#')) throw clickErr;
            }
          }
          const abs = new URL(target.href || target.url, page.url()).href;
          await page.goto(abs, { waitUntil: 'domcontentloaded', timeout: 25000 });
          await page.waitForTimeout(800);
        }, { safety: 'read-only', allowThirdAttempt });
        navRetryCount = navRes.retryCount;
        if (!navRes.passed) navError = navRes.lastError?.message || 'Navigation failed';
      }

      target.explorationStatus = navError ? 'failed' : 'completed';

      s.liveProgress.currentSection = 'Viewport & DOM Scan';
      const scrollInfo = await scrollAndScanViewportByViewport(page, dir, stepNum, msg => {
        s.status = msg;
        s.liveProgress.currentAction = msg;
      });
      if (scrollInfo.screenshots.length) {
        s.liveProgress.latestScreenshot = `/reports/${encodeURIComponent(id)}/${scrollInfo.screenshots[0].file}`;
      }

      const bomDomWpt = await collectBomDomWptMetrics(page);
      const sections = await analyzeSections(page);
      const elements = await discoverInteractiveElements(page);

      s.liveProgress.currentSection = 'Functional Testing';
      const { formResult, generatedCases, recordedActions } = await runPageFunctionalTests(page, {
        dir,
        stepNum,
        category: s.classification.category,
        networkEvents: s.networkEvents,
        allowThirdAttempt,
        onActivity: act => {
          s.liveProgress.currentAction = act.action;
          s.liveProgress.currentElement = act.element;
        }
      });

      scriptSteps.push({
        step: scriptSteps.length + 1,
        action: i === 0 ? 'goto' : (target.selector ? 'click' : 'goto'),
        url: page.url(),
        label: target.name,
        selector: target.selector || '',
        target: target.selector ? { selector: target.selector } : (target.role ? { role: target.role, name: target.name } : null),
        expected: `Page ${target.name} loads cleanly`
      });
      for (const act of (recordedActions || [])) {
        scriptSteps.push({ step: scriptSteps.length + 1, ...act });
      }

      const tabNetwork = s.networkEvents.slice(netStartIdx);
      const tabAssets = s.assetRequests.slice(assetStartIdx);
      const mediaIntelligence = analyzeMediaAssets(
        parsed.origin,
        scrollInfo.inventory.images,
        scrollInfo.inventory.media,
        tabNetwork,
        tabAssets
      );
      const apiParity = await verifyApiVsFrontendParity(page, tabNetwork, tabAssets);
      const failedRequests = tabNetwork.filter(n => n.outcome === 'failed' || (n.responseStatus && n.responseStatus >= 400));
      const failedAssets = tabAssets.filter(a => !a.ok);
      if (tabNetwork.length) s.liveProgress.currentApi = tabNetwork[tabNetwork.length - 1].target;

      const pagePath = (() => { try { return new URL(page.url()).pathname; } catch { return '/'; } })();
      rawTestCases.push({
        name: `Load & inspect ${target.name}`,
        page: pagePath,
        pageUrl: page.url(),
        feature: 'Page Navigation & Render',
        element: target.name,
        actionType: 'navigate',
        preconditions: [`Website ${url} is accessible`],
        testData: null,
        steps: [`Navigate to ${target.name} (${page.url()})`, 'Scroll top-to-bottom and verify DOM, media, and network'],
        expectedResult: 'Page loads with HTTP < 400, zero uncaught page errors, and intact layout.',
        actualResult: navError
          ? `Navigation failed: ${navError}`
          : `Loaded ${page.url()} (${scrollInfo.inventory.images.length} images, ${failedRequests.length} failed APIs, ${s.pageErrors.slice(pageErrStartIdx).length} page errors).`,
        status: navError || failedRequests.some(r => r.responseStatus >= 500) ? 'FAILED' : 'PASSED',
        retryCount: navRetryCount,
        apiInfo: failedRequests[0] ? { endpoint: failedRequests[0].target, status: failedRequests[0].responseStatus } : null,
        failureExplanation: navError || (failedRequests[0] ? `Server returned ${failedRequests[0].responseStatus}` : null),
        evidence: { afterScreenshot: scrollInfo.screenshots[0]?.file || null }
      });

      rawTestCases.push(...generatedCases);

      s.tabs.push({
        step: stepNum,
        label: target.name,
        url: page.url(),
        title: await page.title().catch(() => ''),
        navigationSource: target.navigationSource,
        navError,
        scrollInfo,
        bomDomWpt,
        sections,
        elements,
        mediaIntelligence,
        formResult,
        networkCount: tabNetwork.length,
        failedRequests: failedRequests.map(r => ({ target: r.target, status: r.responseStatus || 'failed', error: r.errorText || '' })),
        failedAssets: failedAssets.slice(0, 20),
        apiParity,
        consoleErrors: s.consoleErrors.slice(consoleStartIdx),
        pageErrors: s.pageErrors.slice(pageErrStartIdx)
      });

      s.liveProgress.pagesCompleted = s.tabs.length;
      s.liveProgress.passed = rawTestCases.filter(t => t.status === 'PASSED').length;
      s.liveProgress.failed = rawTestCases.filter(t => t.status === 'FAILED').length;
    }

    s.finalUrl = page.url();
    const autotestVideo = page.video?.();
    await context.close().catch(() => {});
    if (autotestVideo) {
      try { s.autotestVideoPath = await autotestVideo.path(); } catch {}
    }

    s.phase = 'analyzing';
    s.status = 'Tracking issues, comparing history & generating AI report';
    s.liveProgress.currentAction = 'Running historical regression & LLM analysis';

    const store = ensureStore();
    const websiteRecord = upsertWebsite(store, {
      url,
      title: s.tabs[0]?.title || parsed.hostname,
      classification: s.classification,
      sitemapPages: s.sitemap
    });

    s.testCases = upsertTestCases(store, websiteRecord.websiteId, s.id, rawTestCases);
    const verifiedIssues = extractVerifiedIssues(s.tabs, s.testCases);
    s.issues = trackIssues(store, websiteRecord.websiteId, s.id, verifiedIssues);

    const ttfbList = s.tabs.map(t => t.bomDomWpt?.wpt?.navigation?.ttfbMs).filter(v => typeof v === 'number');
    const avgTtfbMs = ttfbList.length ? Math.round(ttfbList.reduce((a, b) => a + b, 0) / ttfbList.length) : null;

    const currentExecSummary = {
      runId: s.id,
      websiteId: websiteRecord.websiteId,
      mode: 'autotest',
      startUrl: url,
      category: s.classification.category,
      startedAt: s.startedAt,
      finishedAt: stamp(),
      pagesDiscovered: s.sitemap.length,
      pagesTested: s.tabs.length,
      pageUrls: s.tabs.map(t => t.url),
      totalTestCases: s.testCases.length,
      passed: s.testCases.filter(t => t.status === 'PASSED').length,
      failed: s.testCases.filter(t => t.status === 'FAILED').length,
      blocked: s.testCases.filter(t => t.status === 'BLOCKED').length,
      skipped: s.testCases.filter(t => t.status === 'SKIPPED').length,
      newIssuesCount: s.issues.activeIssues.filter(i => i.lifecycleState === 'NEW').length,
      resolvedIssuesCount: s.issues.resolvedIssues.length,
      activeIssues: s.issues.activeIssues.length,
      avgTtfbMs,
      testCaseSnapshots: s.testCases.map(t => ({ id: t.id, signature: t.signature, name: t.name, status: t.status })),
      // Per-page snapshots for the next-run side-by-side diff
      pageSnapshots: s.tabs.map(t => ({
        url: t.url,
        label: t.label,
        title: t.title || '',
        buttonCount: t.scrollInfo?.inventory?.buttons?.length ?? 0,
        linkCount: t.scrollInfo?.inventory?.links?.length ?? 0,
        imageCount: t.scrollInfo?.inventory?.images?.length ?? 0,
        brokenImages: (t.scrollInfo?.inventory?.images || []).filter(i => i.broken).length,
        mediaCount: t.scrollInfo?.inventory?.media?.length ?? 0,
        ttfbMs: t.bomDomWpt?.wpt?.navigation?.ttfbMs ?? null,
        fcpMs: t.bomDomWpt?.wpt?.paint?.firstContentfulPaintMs ?? null,
        domNodes: t.bomDomWpt?.dom?.totalNodes ?? 0,
        consoleErrors: t.consoleErrors?.length ?? 0,
        pageErrors: t.pageErrors?.length ?? 0,
        apiParityStatuses: (t.apiParity || []).map(p => ({ url: p.apiUrl, status: p.parityStatus, items: p.apiItemCount }))
      })),
      reportPath: `reports/${s.id}/report.html`
    };

    const prevExec = getPreviousExecution(store, websiteRecord.websiteId, s.id);
    s.comparison = compareWithHistory(prevExec, currentExecSummary, s.issues);

    // Enrich comparison with per-page snapshots for the side-by-side diff in the report
    if (prevExec?.pageSnapshots) {
      s.comparison.previousPageSnapshots = prevExec.pageSnapshots;
    }

    // Build human-recorded run comparison block
    const latestHumanRun = getLatestHumanRun(store, websiteRecord.websiteId, s.id);
    if (latestHumanRun) {
      const autotestPassed = s.testCases.filter(t => t.status === 'PASSED').length;
      const autotestFailed = s.testCases.filter(t => t.status === 'FAILED').length;
      const diffs = [
        { kind: 'Pages tested', autotest: s.tabs.length, human: latestHumanRun.pagesTested ?? '—', match: s.tabs.length === latestHumanRun.pagesTested },
        { kind: 'Test cases', autotest: s.testCases.length, human: latestHumanRun.totalTestCases ?? '—', match: s.testCases.length === latestHumanRun.totalTestCases },
        { kind: 'Passed', autotest: autotestPassed, human: latestHumanRun.passed ?? '—', match: autotestPassed === latestHumanRun.passed },
        { kind: 'Failed', autotest: autotestFailed, human: latestHumanRun.failed ?? '—', match: autotestFailed === latestHumanRun.failed },
        { kind: 'Website category', autotest: s.classification?.category, human: latestHumanRun.category ?? '—', match: s.classification?.category === latestHumanRun.category },
        { kind: 'Active issues', autotest: s.issues.activeIssues.length, human: latestHumanRun.activeIssues ?? '—', match: s.issues.activeIssues.length === latestHumanRun.activeIssues }
      ];
      s.humanRunComparison = {
        autotestRunId: s.id,
        humanRunId: latestHumanRun.runId,
        humanSteps: latestHumanRun.recordedSteps ?? '—',
        humanActions: latestHumanRun.userActions ?? '—',
        humanRecordedAt: latestHumanRun.finishedAt ?? '—',
        autotestPages: s.tabs.length,
        autotestTestCases: s.testCases.length,
        autotestPassed,
        diffs
      };
    }

    s.analysis = await generateMeaningfulObservations({
      url,
      classification: s.classification,
      pages: s.tabs,
      testCases: s.testCases,
      issues: s.issues,
      comparison: s.comparison
    });

    s.automationScript = {
      version: '1.0',
      websiteUrl: url,
      category: s.classification.category,
      passNumber: 1,
      createdAt: stamp(),
      steps: scriptSteps
    };
    fs.writeFileSync(path.join(dir, 'automation-script.json'), JSON.stringify(s.automationScript, null, 2));
    s.passNumber = 1;

    s.finishedAt = currentExecSummary.finishedAt;
    s.status = s.analysis?.passFail || (currentExecSummary.failed > 0 ? 'FAIL' : 'PASS');
    currentExecSummary.status = s.status;
    currentExecSummary.passNumber = 1;
    recordExecution(store, currentExecSummary);
    saveStore(store);
    s.phase = 'complete';
  } catch (err) {
    s.processingError = err.stack || err.message;
    s.finishedAt = stamp();
    s.status = 'Failed';
    s.phase = 'failed';
    await context.close().catch(() => {});
  }

  return s;
}

/**
 * Multi-Pass Retest: Replays a saved automation-script.json step-by-step in Firefox,
 * cross-checking every click and input fill, and comparing against the previous pass.
 */
async function runRetestFromScript(sourceSession, options = {}) {
  const script = sourceSession.automationScript;
  if (!script || !Array.isArray(script.steps) || !script.steps.length) {
    throw new Error('This report has no saved JSON automation script to replay.');
  }

  const url = script.websiteUrl || sourceSession.startUrl;
  const parsed = new URL(url);
  const passNumber = (sourceSession.passNumber || 1) + 1;
  const id = `retest-p${passNumber}-${new Date().toISOString().replace(/[:.]/g, '-')}-${parsed.hostname.replace(/[^a-z0-9-_]/gi, '-').slice(0, 35)}`;
  const dir = path.join(options.reportsDir, id);
  const profileDir = path.join(options.profilesDir, id);
  fs.mkdirSync(dir, { recursive: true });
  fs.mkdirSync(profileDir, { recursive: true });
  fs.mkdirSync(path.join(dir, 'video-autotest'), { recursive: true });

  const s = {
    id,
    mode: 'autotest',
    isRetest: true,
    passNumber,
    parentRunId: sourceSession.id,
    websiteId: normalizeWebsiteId(url),
    dir,
    profileDir,
    startUrl: url,
    phase: 'autotesting',
    status: `Pass #${passNumber}: Replaying saved JSON automation script`,
    startedAt: stamp(),
    classification: sourceSession.classification || { category: script.category || 'Business websites', confidence: 'high', reasoning: 'Inherited from baseline run.' },
    sitemap: sourceSession.sitemap || [],
    tabs: [],
    testCases: [],
    issues: { activeIssues: [], resolvedIssues: [] },
    comparison: null,
    automationScript: { ...script, passNumber, retestedAt: stamp() },
    networkEvents: [],
    assetRequests: [],
    consoleErrors: [],
    pageErrors: [],
    pendingNetwork: new Map(),
    liveProgress: {
      currentPage: url,
      currentSection: `Pass #${passNumber} Replay`,
      currentAction: 'Launching Firefox for Multi-Pass Retest',
      currentElement: '',
      currentApi: '',
      latestScreenshot: null,
      pagesDiscovered: script.steps.length,
      pagesCompleted: 0,
      passed: 0,
      failed: 0
    }
  };
  if (options.onSessionInit) options.onSessionInit(s);

  const context = await firefox.launchPersistentContext(profileDir, {
    headless: !!options.headless,
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: path.join(dir, 'video-autotest'), size: { width: 1920, height: 1080 } },
    acceptDownloads: true
  });
  s.browserContext = context;
  const attach = p => attachNetworkAndErrorListeners(p, s, { maxNetworkEvents: 350, captureJsonBodies: true });
  const page = context.pages()[0] || (await context.newPage());
  attach(page);
  context.on('page', newPage => { attach(newPage); });

  const rawTestCases = [];

  try {
    for (let i = 0; i < script.steps.length; i++) {
      const st = script.steps[i];
      const netStart = s.networkEvents.length;
      const assetStart = s.assetRequests.length;
      const consoleStart = s.consoleErrors.length;
      const pageErrStart = s.pageErrors.length;

      s.status = `Pass #${passNumber} · Step ${i + 1}/${script.steps.length}: ${st.action} ${st.label || st.url}`;
      s.liveProgress.currentPage = st.url || page.url();
      s.liveProgress.currentAction = `Replaying ${st.action}: ${st.label || ''}`;
      s.liveProgress.currentElement = st.label || st.selector || '';

      const beforeUrl = page.url();
      const beforeTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);

      let crossCheck = { verified: false, missed: false, method: st.action, reason: '' };
      let execError = null;
      let retryCount = 0;

      if (st.action === 'goto') {
        const res = await executeWithRetry(async () => {
          await page.goto(st.url, { waitUntil: 'domcontentloaded', timeout: 35000 });
          await page.waitForTimeout(800);
          await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});
        }, { safety: 'read-only' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        crossCheck = { verified: res.passed, missed: !res.passed, method: 'navigation-url', reason: res.passed ? `Loaded ${page.url()}` : execError };

        const scrollInfo = await scrollAndScanViewportByViewport(page, dir, i + 1, msg => { s.liveProgress.currentAction = msg; });
        const bomDomWpt = await collectBomDomWptMetrics(page);
        const sections = await analyzeSections(page);
        const tabNet = s.networkEvents.slice(netStart);
        const tabAssets = s.assetRequests.slice(assetStart);
        const apiParity = await verifyApiVsFrontendParity(page, tabNet, tabAssets);
        if (scrollInfo.screenshots[0]) s.liveProgress.latestScreenshot = `/reports/${encodeURIComponent(id)}/${scrollInfo.screenshots[0].file}`;

        s.tabs.push({
          step: s.tabs.length + 1,
          label: st.label || `Page ${s.tabs.length + 1}`,
          url: page.url(),
          title: await page.title().catch(() => ''),
          navigationSource: 'script-replay',
          navError: execError,
          scrollInfo,
          bomDomWpt,
          sections,
          mediaIntelligence: analyzeMediaAssets(parsed.origin, scrollInfo.inventory.images, scrollInfo.inventory.media, tabNet, tabAssets),
          formResult: { tested: false, reason: 'Actions replayed individually below', interactions: [] },
          networkCount: tabNet.length,
          failedRequests: tabNet.filter(n => n.outcome === 'failed' || n.responseStatus >= 400).map(r => ({ target: r.target, status: r.responseStatus || 'failed' })),
          failedAssets: tabAssets.filter(a => !a.ok).slice(0, 20),
          apiParity,
          consoleErrors: s.consoleErrors.slice(consoleStart),
          pageErrors: s.pageErrors.slice(pageErrStart)
        });
      } else if (st.action === 'click') {
        const res = await executeWithRetry(async () => {
          try {
            const loc = await resolveLocator(page, st.target || { selector: st.selector });
            await loc.click({ timeout: 7000 });
          } catch (err) {
            if (st.coordinates?.x && st.coordinates?.y) {
              await page.mouse.click(st.coordinates.x, st.coordinates.y);
            } else throw err;
          }
          await page.waitForTimeout(500);
        }, { safety: 'read-only' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        const afterUrl = page.url();
        const afterTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);
        const apisFired = s.networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType)).length;
        const changed = afterUrl !== beforeUrl || Math.abs(afterTextLen - beforeTextLen) > 5 || apisFired > 0;
        crossCheck = {
          verified: res.passed && changed,
          missed: res.passed && !changed,
          method: 'click-dom-api-diff',
          reason: !res.passed ? execError : changed ? `Click verified (${afterUrl !== beforeUrl ? 'URL changed' : apisFired ? `${apisFired} API(s)` : 'DOM updated'})` : 'Click executed but no URL/DOM/API change detected (missed/no-op)'
        };
      } else if (st.action === 'fill' || st.action === 'select') {
        let readBack = '';
        const res = await executeWithRetry(async () => {
          const loc = await resolveLocator(page, st.target || { selector: st.selector });
          if (st.action === 'select') {
            try { await loc.selectOption(String(st.value), { timeout: 6000 }); }
            catch { await loc.selectOption({ label: String(st.value) }, { timeout: 6000 }); }
            readBack = await loc.evaluate(el => el.options?.[el.selectedIndex]?.text || el.value || '').catch(() => '');
          } else {
            await loc.fill(String(st.value), { timeout: 6000 });
            readBack = await loc.inputValue({ timeout: 3000 }).catch(() => '');
          }
          if (st.submit) {
            await loc.press('Enter', { timeout: 5000 }).catch(() => {});
            await page.waitForTimeout(800);
          }
        }, { safety: 'reversible' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        const expStr = String(st.value || '').trim().toLowerCase();
        const actStr = String(readBack || '').trim().toLowerCase();
        const ok = res.passed && (actStr.includes(expStr) || (expStr.includes(actStr) && actStr.length > 0));
        crossCheck = {
          verified: ok,
          missed: !ok,
          method: `${st.action}-readback`,
          expectedValue: st.value,
          actualValue: readBack,
          reason: ok ? `Verified "${readBack}" persisted` : `Missed/cleared: expected "${st.value}", got "${readBack}"`
        };
      }

      const shot = await capture(page, dir, `retest-step-${i + 1}`, 'after');
      if (shot.screenshot) s.liveProgress.latestScreenshot = `/reports/${encodeURIComponent(id)}/${shot.screenshot}`;
      const correlatedApis = s.networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType));
      const failedApi = correlatedApis.find(a => a.outcome === 'failed' || a.responseStatus >= 400);
      const passed = crossCheck.verified && !failedApi;

      rawTestCases.push({
        name: `[Pass #${passNumber}] ${st.action.toUpperCase()}: ${st.label || st.url}`,
        page: (() => { try { return new URL(page.url()).pathname; } catch { return '/'; } })(),
        pageUrl: page.url(),
        feature: `Recorded Script Replay (${st.action})`,
        element: st.label || st.selector || st.url,
        actionType: st.action,
        preconditions: [`Pass #${passNumber} replaying ${sourceSession.id}`],
        testData: st.value ?? null,
        steps: [`Replay ${st.action} on ${st.label || st.url}`, 'Cross-check action outcome'],
        expectedResult: st.expected || 'Action executes and passes cross-check',
        actualResult: passed ? `Cross-check VERIFIED: ${crossCheck.reason}` : `FAILED: ${execError || crossCheck.reason}`,
        status: passed ? 'PASSED' : 'FAILED',
        crossCheck,
        keywords: [`Pass #${passNumber}`, st.action.toUpperCase(), st.label || '', crossCheck.verified ? 'VERIFIED' : 'MISSED'],
        beforeObservation: `Before ${st.action} on ${beforeUrl}`,
        retryCount,
        apiInfo: correlatedApis[0] ? { endpoint: correlatedApis[0].target, status: correlatedApis[0].responseStatus } : null,
        failureExplanation: passed ? null : (execError || crossCheck.reason),
        evidence: { afterScreenshot: shot.screenshot }
      });

      s.liveProgress.pagesCompleted = i + 1;
      s.liveProgress.passed = rawTestCases.filter(t => t.status === 'PASSED').length;
      s.liveProgress.failed = rawTestCases.filter(t => t.status === 'FAILED').length;
    }

    s.finalUrl = page.url();
    const vid = page.video?.();
    await context.close().catch(() => {});
    if (vid) { try { s.autotestVideoPath = await vid.path(); } catch {} }

    s.phase = 'analyzing';
    s.status = `Pass #${passNumber}: Comparing against previous run & generating report`;
    fs.writeFileSync(path.join(dir, 'automation-script.json'), JSON.stringify(s.automationScript, null, 2));

    const store = ensureStore();
    const websiteRecord = upsertWebsite(store, { url, title: s.tabs[0]?.title || parsed.hostname, classification: s.classification, sitemapPages: s.sitemap });
    s.testCases = upsertTestCases(store, websiteRecord.websiteId, s.id, rawTestCases);
    const verifiedIssues = extractVerifiedIssues(s.tabs, s.testCases);
    s.issues = trackIssues(store, websiteRecord.websiteId, s.id, verifiedIssues);

    const currentExecSummary = {
      runId: s.id,
      websiteId: websiteRecord.websiteId,
      mode: 'autotest',
      isRetest: true,
      passNumber,
      parentRunId: sourceSession.id,
      startUrl: url,
      category: s.classification.category,
      startedAt: s.startedAt,
      finishedAt: stamp(),
      pagesDiscovered: script.steps.length,
      pagesTested: s.tabs.length,
      pageUrls: s.tabs.map(t => t.url),
      totalTestCases: s.testCases.length,
      passed: s.testCases.filter(t => t.status === 'PASSED').length,
      failed: s.testCases.filter(t => t.status === 'FAILED').length,
      blocked: 0,
      skipped: 0,
      newIssuesCount: s.issues.activeIssues.filter(i => i.lifecycleState === 'NEW').length,
      resolvedIssuesCount: s.issues.resolvedIssues.length,
      testCaseSnapshots: s.testCases.map(t => ({ id: t.id, signature: t.signature, name: t.name, status: t.status })),
      reportPath: `reports/${s.id}/report.html`
    };

    const prevExec = getPreviousExecution(store, websiteRecord.websiteId, s.id);
    s.comparison = compareWithHistory(prevExec, currentExecSummary, s.issues);

    // Enrich comparison with per-page snapshots for the side-by-side diff in the report
    if (prevExec?.pageSnapshots) {
      s.comparison.previousPageSnapshots = prevExec.pageSnapshots;
    }

    // Build human-recorded run comparison block
    const latestHumanRun = getLatestHumanRun(store, websiteRecord.websiteId, s.id);
    if (latestHumanRun) {
      const autotestPassed = s.testCases.filter(t => t.status === 'PASSED').length;
      const autotestFailed = s.testCases.filter(t => t.status === 'FAILED').length;
      const diffs = [
        { kind: 'Pages tested', autotest: s.tabs.length, human: latestHumanRun.pagesTested ?? '—', match: s.tabs.length === latestHumanRun.pagesTested },
        { kind: 'Test cases', autotest: s.testCases.length, human: latestHumanRun.totalTestCases ?? '—', match: s.testCases.length === latestHumanRun.totalTestCases },
        { kind: 'Passed', autotest: autotestPassed, human: latestHumanRun.passed ?? '—', match: autotestPassed === latestHumanRun.passed },
        { kind: 'Failed', autotest: autotestFailed, human: latestHumanRun.failed ?? '—', match: autotestFailed === latestHumanRun.failed },
        { kind: 'Website category', autotest: s.classification?.category, human: latestHumanRun.category ?? '—', match: s.classification?.category === latestHumanRun.category },
        { kind: 'Active issues', autotest: s.issues.activeIssues.length, human: latestHumanRun.activeIssues ?? '—', match: s.issues.activeIssues.length === latestHumanRun.activeIssues }
      ];
      s.humanRunComparison = {
        autotestRunId: s.id,
        humanRunId: latestHumanRun.runId,
        humanSteps: latestHumanRun.recordedSteps ?? '—',
        humanActions: latestHumanRun.userActions ?? '—',
        humanRecordedAt: latestHumanRun.finishedAt ?? '—',
        autotestPages: s.tabs.length,
        autotestTestCases: s.testCases.length,
        autotestPassed,
        diffs
      };
    }
    s.analysis = await generateMeaningfulObservations({
      url,
      classification: s.classification,
      pages: s.tabs,
      testCases: s.testCases,
      issues: s.issues,
      comparison: s.comparison
    });

    s.finishedAt = currentExecSummary.finishedAt;
    s.status = s.analysis?.passFail || (currentExecSummary.failed > 0 ? 'FAIL' : 'PASS');
    currentExecSummary.status = s.status;
    recordExecution(store, currentExecSummary);
    saveStore(store);
    s.phase = 'complete';
  } catch (err) {
    s.processingError = err.stack || err.message;
    s.finishedAt = stamp();
    s.status = 'Failed';
    s.phase = 'failed';
    await context.close().catch(() => {});
  }

  return s;
}

module.exports = { runAutotest, runRetestFromScript };
