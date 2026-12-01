const path = require('path');

const stamp = () => new Date().toISOString();
const safeName = s => String(s || 'browser-test').replace(/[^a-z0-9-_]/gi, '-').slice(0, 55) || 'browser-test';
const safeUrl = value => {
  try {
    const u = new URL(value);
    return `${u.origin}${u.pathname}`;
  } catch {
    return String(value || '').split('?')[0].split('#')[0];
  }
};

async function snapshot(page) {
  return page.evaluate(() => {
    const clean = (v, n = 500) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isVisible = el => {
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0;
    };
    const buildSelector = el => {
      if (el.id) return `#${CSS.escape(el.id)}`;
      const testId = el.getAttribute('data-testid');
      if (testId) return `[data-testid="${testId.replace(/"/g, '\\"')}"]`;
      const name = el.getAttribute('name');
      const tag = el.tagName.toLowerCase();
      if (name) return `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
      const aria = el.getAttribute('aria-label');
      if (aria) return `${tag}[aria-label="${aria.replace(/"/g, '\\"')}"]`;
      const parts = [];
      let cur = el;
      while (cur && cur.nodeType === 1 && parts.length < 4) {
        let part = cur.tagName.toLowerCase();
        if (cur.id) {
          parts.unshift(`#${CSS.escape(cur.id)}`);
          break;
        }
        const parent = cur.parentElement;
        if (parent) {
          const siblings = [...parent.children].filter(c => c.tagName === cur.tagName);
          if (siblings.length > 1) {
            part += `:nth-of-type(${siblings.indexOf(cur) + 1})`;
          }
        }
        parts.unshift(part);
        cur = parent;
      }
      return parts.join(' > ');
    };
    const isSensitive = el => {
      const t = (el.getAttribute('type') || '').toLowerCase();
      if (t === 'password') return true;
      const sig = `${el.name || ''} ${el.id || ''} ${el.getAttribute('aria-label') || ''} ${el.getAttribute('placeholder') || ''}`;
      return /password|passwd|pwd|secret|token|cvv|cvc|ssn|pin/i.test(sig);
    };

    const selectorQuery = 'a,button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=radio],[role=switch],[contenteditable=true],[data-testid]';
    const rawElements = [...document.querySelectorAll(selectorQuery)];
    const visibleFirst = rawElements.filter(isVisible).slice(0, 180);
    const elements = visibleFirst.map((el, i) => {
      const tag = el.tagName.toLowerCase();
      const sensitive = isSensitive(el);
      let value;
      if (!sensitive && ['input', 'textarea', 'select'].includes(tag)) {
        if (tag === 'select') {
          value = clean(el.options?.[el.selectedIndex]?.text || el.value, 120);
        } else if ((el.type || '').toLowerCase() !== 'file') {
          value = clean(el.value, 120);
        }
      }
      return {
        index: i,
        tag,
        role: el.getAttribute('role'),
        text: clean(el.innerText || el.getAttribute('aria-label') || el.title || el.value, 160),
        ariaLabel: clean(el.getAttribute('aria-label'), 120),
        placeholder: clean(el.getAttribute('placeholder'), 120),
        name: clean(el.getAttribute('name'), 100),
        type: clean(el.getAttribute('type'), 40),
        href: el.getAttribute('href'),
        selector: buildSelector(el),
        value,
        disabled: !!el.disabled,
        checked: !!el.checked
      };
    });

    return {
      url: location.href,
      title: document.title,
      readyState: document.readyState,
      scrollX,
      scrollY,
      viewport: { width: innerWidth, height: innerHeight },
      document: {
        width: document.documentElement.scrollWidth,
        height: document.documentElement.scrollHeight
      },
      text: clean(document.body?.innerText, 18000),
      elements
    };
  });
}

async function capture(page, dir, id, phase, suppliedDom = null) {
  const e = { capturedAt: stamp(), url: page.url(), title: '', text: '', dom: suppliedDom, screenshot: null };
  try {
    if (!e.dom) e.dom = await snapshot(page);
    e.url = e.dom.url || e.url;
    e.title = e.dom.title || '';
    e.text = e.dom.text || '';
  } catch (err) {
    e.captureError = err.message;
  }
  try {
    const file = path.join(dir, `event-${String(id).padStart(4, '0')}-${phase}.png`);
    await page.screenshot({ path: file, fullPage: true, animations: 'disabled', timeout: 20000 });
    e.screenshot = path.basename(file);
  } catch (err) {
    e.screenshotError = err.message;
  }
  return e;
}

async function resolveLocator(page, t) {
  if (!t || typeof t !== 'object') throw new Error('Action target is missing');
  const candidates = [];
  if (t.role && t.name) candidates.push(page.getByRole(t.role, { name: t.name, exact: !!t.exact }));
  if (t.label) candidates.push(page.getByLabel(t.label, { exact: !!t.exact }));
  if (t.placeholder) candidates.push(page.getByPlaceholder(t.placeholder, { exact: !!t.exact }));
  if (t.selector) candidates.push(page.locator(t.selector));
  if (t.text) candidates.push(page.getByText(t.text, { exact: !!t.exact }));
  if (t.role && t.name) candidates.push(page.getByText(t.name, { exact: false }));
  if (!candidates.length) throw new Error('Target needs role+name, label, placeholder, text, or selector');

  for (const loc of candidates) {
    try {
      if ((await loc.count()) > 0) return loc.first();
    } catch {}
  }
  return candidates[0].first();
}

async function performAction(page, action) {
  const type = action.type;
  const targetStr = JSON.stringify(action.target || '').toLowerCase();
  if (['delete', 'purchase', 'payment', 'send', 'publish', 'checkout'].includes(type)) {
    throw new Error(`Safety stop: '${type}' requires manual approval.`);
  }
  if (['submit', 'confirm'].includes(type) && /pay|purchase|buy|delete|remove|checkout|send|publish|order/.test(targetStr)) {
    throw new Error(`Safety stop: consequential '${type}' requires manual approval.`);
  }

  switch (type) {
    case 'goto': {
      const u = new URL(action.url);
      if (!['http:', 'https:'].includes(u.protocol)) throw new Error('Only HTTP(S) navigation is permitted');
      await page.goto(action.url, { waitUntil: 'domcontentloaded', timeout: 45000 });
      break;
    }
    case 'goBack':
      await page.goBack({ waitUntil: 'domcontentloaded', timeout: 20000 });
      break;
    case 'click': {
      const loc = await resolveLocator(page, action.target);
      await loc.click({ timeout: 12000 });
      break;
    }
    case 'hover': {
      const loc = await resolveLocator(page, action.target);
      await loc.hover({ timeout: 12000 });
      break;
    }
    case 'fill': {
      const loc = await resolveLocator(page, action.target);
      await loc.fill(String(action.value ?? ''), { timeout: 12000 });
      break;
    }
    case 'type': {
      const loc = await resolveLocator(page, action.target);
      await loc.pressSequentially(String(action.value ?? ''), { timeout: 12000 });
      break;
    }
    case 'select': {
      const loc = await resolveLocator(page, action.target);
      const val = String(action.value ?? '');
      try {
        await loc.selectOption(val, { timeout: 8000 });
      } catch {
        await loc.selectOption({ label: val }, { timeout: 8000 });
      }
      break;
    }
    case 'check': {
      const loc = await resolveLocator(page, action.target);
      await loc.check({ timeout: 12000 });
      break;
    }
    case 'uncheck': {
      const loc = await resolveLocator(page, action.target);
      await loc.uncheck({ timeout: 12000 });
      break;
    }
    case 'press': {
      const loc = await resolveLocator(page, action.target);
      await loc.press(String(action.key || 'Enter'), { timeout: 12000 });
      break;
    }
    case 'scroll':
      await page.evaluate(n => window.scrollBy(0, Number(n) || 500), action.amount);
      break;
    case 'wait':
      await page.waitForTimeout(Math.min(Number(action.ms || 800), 8000));
      break;
    default:
      throw new Error(`Unsupported action '${type}'`);
  }
}

function compareStates(previous, current) {
  const diffs = [];
  const oldState = previous || {};
  const newState = current || {};
  if (oldState.url !== newState.url) {
    diffs.push({ kind: 'URL changed', text: `${oldState.url || '(none)'} → ${newState.url || '(none)'}` });
  }
  if (oldState.title !== newState.title) {
    diffs.push({ kind: 'Page title changed', text: `${oldState.title || '(none)'} → ${newState.title || '(none)'}` });
  }
  const lines = v => new Set(String(v || '').split(/\n+/).map(x => x.trim()).filter(x => x.length > 2));
  const a = lines(oldState.text);
  const b = lines(newState.text);
  const added = [...b].filter(x => !a.has(x)).slice(0, 18);
  const removed = [...a].filter(x => !b.has(x)).slice(0, 18);
  added.forEach(x => diffs.push({ kind: 'New content', text: x }));
  removed.forEach(x => diffs.push({ kind: 'Removed content', text: x }));
  return diffs;
}

/**
 * Extracts primary data arrays from a parsed JSON API response so we can verify
 * whether all returned items are rendered/visible in the frontend.
 */
function extractApiItems(json) {
  if (!json || typeof json !== 'object') return { arrayPath: null, items: [] };

  let bestPath = null;
  let bestArr = null;

  if (Array.isArray(json)) {
    bestPath = '$';
    bestArr = json;
  } else {
    const preferredKeys = ['data', 'items', 'results', 'records', 'rows', 'list', 'entries', 'products', 'users', 'models', 'posts', 'hits'];
    for (const k of preferredKeys) {
      if (Array.isArray(json[k]) && json[k].length > 0) {
        bestPath = k;
        bestArr = json[k];
        break;
      }
    }
    if (!bestArr) {
      const scan = (obj, prefix, depth) => {
        if (!obj || typeof obj !== 'object' || depth > 2) return;
        for (const [k, v] of Object.entries(obj)) {
          const p = prefix ? `${prefix}.${k}` : k;
          if (Array.isArray(v) && v.length > 0 && (!bestArr || v.length > bestArr.length)) {
            bestPath = p;
            bestArr = v;
          } else if (v && typeof v === 'object' && !Array.isArray(v)) {
            scan(v, p, depth + 1);
          }
        }
      };
      scan(json, '', 0);
    }
  }

  if (!bestArr) return { arrayPath: null, items: [] };

  const labelKeys = ['name', 'title', 'label', 'heading', 'displayName', 'username', 'email', 'slug', 'code', 'id', 'text', 'description', 'price', 'category', 'brand'];
  const imageKeyRe = /img|image|thumb|thumbnail|avatar|icon|photo|picture|pic|poster|cover|banner|logo|src/i;
  const imageUrlRe = /(\.(png|jpe?g|webp|gif|svg|avif)(\?.*)?$|^data:image\/)/i;

  const items = bestArr.slice(0, 200).map((entry, idx) => {
    if (entry === null || entry === undefined) return { index: idx, primaryText: '', tokens: [], imageUrls: [] };
    if (typeof entry !== 'object') return { index: idx, primaryText: String(entry).trim(), tokens: [String(entry).trim()].filter(Boolean), imageUrls: [] };
    const tokens = [];
    const imageUrls = [];

    const scanObj = (obj, depth = 0) => {
      if (!obj || typeof obj !== 'object' || depth > 2) return;
      for (const [k, v] of Object.entries(obj)) {
        if (v === null || v === undefined) continue;
        if (typeof v === 'object') {
          if (Array.isArray(v) && v.length > 0 && typeof v[0] === 'string' && imageKeyRe.test(k)) {
            if (v[0].trim()) imageUrls.push(v[0].trim());
          } else if (!Array.isArray(v)) {
            scanObj(v, depth + 1);
          }
          continue;
        }
        const s = String(v).trim();
        if (!s) continue;
        if (imageUrlRe.test(s) || (imageKeyRe.test(k) && (/^https?:\/\//i.test(s) || s.startsWith('/') || s.startsWith('data:image')))) {
          imageUrls.push(s);
        } else if (labelKeys.includes(k) && s.length >= 2 && s.length <= 160) {
          tokens.push(s);
        }
      }
    };

    scanObj(entry, 0);

    if (tokens.length === 0) {
      for (const v of Object.values(entry)) {
        if (v !== null && v !== undefined && typeof v !== 'object') {
          const s = String(v).trim();
          if (s.length >= 2 && s.length <= 120 && !imageUrlRe.test(s)) {
            tokens.push(s);
            if (tokens.length >= 3) break;
          }
        }
      }
    }

    const uniqueTokens = [...new Set(tokens)].slice(0, 6);
    const uniqueImages = [...new Set(imageUrls)].slice(0, 4);
    return {
      index: idx,
      primaryText: uniqueTokens[0] || '',
      tokens: uniqueTokens,
      imageUrls: uniqueImages
    };
  });

  return { arrayPath: bestPath, totalCount: bestArr.length, items };
}

/**
 * Attaches lightweight network API, console, and pageerror listeners to a Playwright page.
 */
function attachNetworkAndErrorListeners(page, state, options = {}) {
  if (page.__pwListenersAttached) return;
  page.__pwListenersAttached = true;
  const maxEvents = options.maxNetworkEvents || 200;
  const captureJsonBodies = !!options.captureJsonBodies;

  page.on('request', request => {
    const kind = request.resourceType();
    if (!['document', 'xhr', 'fetch'].includes(kind)) return;
    if ((state.networkEvents?.length || 0) >= maxEvents) return;
    const item = {
      id: (state.networkEvents?.length || 0) + 1,
      time: stamp(),
      actor: 'website',
      resourceType: kind,
      method: request.method(),
      url: request.url(),
      target: `${request.method()} ${safeUrl(request.url())}`,
      details: 'Request metadata recorded.',
      outcome: 'pending',
      startedAtMs: Date.now()
    };
    state.networkEvents.push(item);
    state.pendingNetwork.set(request, item);
  });

  page.on('requestfailed', request => {
    const item = state.pendingNetwork.get(request);
    if (!item) return;
    item.outcome = 'failed';
    item.durationMs = Date.now() - item.startedAtMs;
    item.errorText = request.failure()?.errorText || 'network error';
    item.details += ` Request failed: ${item.errorText}`;
    state.pendingNetwork.delete(request);
  });

  page.on('response', async response => {
    const req = response.request();
    const kind = req.resourceType();
    if (['image', 'media'].includes(kind)) {
      state.assetRequests = state.assetRequests || [];
      if (state.assetRequests.length < 400) {
        state.assetRequests.push({
          url: response.url(),
          type: kind,
          status: response.status(),
          ok: response.status() < 400,
          contentType: response.headers()['content-type'] || ''
        });
      }
    }
    const item = state.pendingNetwork.get(req);
    if (!item) return;
    item.responseStatus = response.status();
    item.responseStatusText = response.statusText();
    item.durationMs = Date.now() - item.startedAtMs;
    item.outcome = response.status() < 400 ? 'success' : 'failed';
    item.contentType = response.headers()['content-type'] || '';
    item.details += ` Response: HTTP ${response.status()} ${response.statusText()}`;
    state.pendingNetwork.delete(req);

    if (captureJsonBodies && ['xhr', 'fetch'].includes(item.resourceType) && item.contentType.includes('json')) {
      try {
        const text = await response.text();
        if (text && text.length <= 600000) {
          const parsed = JSON.parse(text);
          const extracted = extractApiItems(parsed);
          if (extracted.totalCount > 0) {
            item.apiData = {
              arrayPath: extracted.arrayPath,
              totalCount: extracted.totalCount,
              items: extracted.items
            };
          }
        }
      } catch {}
    }
  });

  page.on('console', msg => {
    if (msg.type() === 'error') {
      state.consoleErrors = (state.consoleErrors || []).concat({
        time: stamp(),
        url: page.url(),
        message: msg.text().slice(0, 500)
      }).slice(-100);
    }
  });

  page.on('pageerror', err => {
    state.pageErrors = (state.pageErrors || []).concat({
      time: stamp(),
      url: page.url(),
      message: err.message
    }).slice(-100);
  });
}

module.exports = {
  stamp,
  safeName,
  safeUrl,
  snapshot,
  capture,
  resolveLocator,
  performAction,
  compareStates,
  extractApiItems,
  attachNetworkAndErrorListeners
};
