const { askLLM, extractJson } = require('./llm');
const { snapshot, capture, resolveLocator } = require('./browser-helpers');

const CATEGORY_TEST_DATA = {
  'E-commerce': { search: 'Laptop', secondarySearch: 'Wireless mouse', category: 'Electronics', quantity: '2', email: 'qa.shopper@example.test', name: 'Alex Tester' },
  'Grocery': { search: 'Milk', secondarySearch: 'Bread', category: 'Dairy', quantity: '2', address: '123 Test Ave', email: 'qa.grocery@example.test' },
  'Educational institutions': { search: 'Mathematics', class: '10', rollNumber: '105', subject: 'Mathematics', name: 'Test Student', email: 'student.qa@example.test' },
  'School management systems': { search: '105', class: '10', rollNumber: '105', subject: 'Mathematics', name: 'Test Student', email: 'student.qa@example.test' },
  'Stock market': { search: 'RELIANCE', secondarySearch: 'TCS', symbol: 'RELIANCE', timeRange: '1D' },
  'Financial services': { search: 'RELIANCE', symbol: 'TCS', timeRange: '1D', email: 'qa.finance@example.test' },
  'Banking': { search: 'Account summary', filter: 'Recent', email: 'qa.bank@example.test' },
  'SaaS applications': { search: 'analytics', filter: 'Active', name: 'QA Workspace', email: 'qa.saas@example.test' },
  'CRM': { search: 'Acme Corp', filter: 'Open', name: 'QA Lead', email: 'qa.crm@example.test' },
  'ERP': { search: 'Inventory', filter: 'Pending', name: 'QA Order', email: 'qa.erp@example.test' },
  'Healthcare': { search: 'Cardiology', name: 'QA Patient', email: 'qa.health@example.test' },
  'Travel and booking': { search: 'New York', name: 'QA Traveler', email: 'qa.travel@example.test' },
  'News and media': { search: 'Technology', email: 'qa.reader@example.test' }
};

function classifyActionSafety(label = '', actionType = 'interact') {
  const txt = `${label} ${actionType}`.toLowerCase();
  if (/delete|remove|destroy|drop|terminate|purchase|buy now|pay|checkout|place order|transfer|wire|trade|send message|publish/.test(txt)) {
    return 'destructive';
  }
  if (/password|token|secret|login|sign in|signup|register|billing|credit card/.test(txt)) {
    return 'sensitive';
  }
  if (/fill|select|search|filter|sort|submit/.test(txt)) {
    return 'reversible';
  }
  return 'read-only';
}

function classifyFailureType(err, correlatedApis = []) {
  const msg = String(err?.message || err || '').toLowerCase();
  if (/timeout|timed out/.test(msg)) return 'Timeout';
  if (/net::|econnrefused|enotfound|network error/.test(msg)) return 'Network failure';
  if (correlatedApis.some(a => a.responseStatus >= 500 || a.responseStatus === 404 || a.responseStatus === 400)) return 'API failure';
  if (correlatedApis.some(a => a.responseStatus === 401 || a.responseStatus === 403)) return 'Authentication failure';
  if (/locator|strict mode|not found|not visible|waiting for/.test(msg)) return 'Selector failure';
  if (/target closed|browser|crash|context/.test(msg)) return 'Browser automation failure';
  if (/llm|json/.test(msg)) return 'LLM analysis failure';
  return 'Application failure';
}

/**
 * RetryManager:
 * - Initial execution: 1 attempt
 * - First failure: retry once immediately (2 attempts)
 * - Max 3 total attempts ONLY when policy.allowThirdAttempt is explicitly true
 * - Never retries destructive actions
 */
async function executeWithRetry(fn, { safety = 'read-only', allowThirdAttempt = false } = {}) {
  const maxAttempts = safety === 'destructive' ? 1 : allowThirdAttempt ? 3 : 2;
  const attempts = [];

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    const startedAt = Date.now();
    try {
      const result = await fn(attempt);
      attempts.push({ attempt, outcome: 'success', durationMs: Date.now() - startedAt });
      return { passed: true, attempts, retryCount: attempt - 1, result };
    } catch (err) {
      attempts.push({ attempt, outcome: 'failed', durationMs: Date.now() - startedAt, error: err.message });
      if (attempt >= maxAttempts) {
        return { passed: false, attempts, retryCount: attempt - 1, lastError: err };
      }
    }
  }
  return { passed: false, attempts, retryCount: 0, lastError: new Error('Execution did not run') };
}

function deterministicFieldValue(inp, category) {
  const presets = CATEGORY_TEST_DATA[category] || CATEGORY_TEST_DATA['SaaS applications'];
  const sig = `${inp.label} ${inp.placeholder} ${inp.name} ${inp.ariaLabel} ${inp.type}`.toLowerCase();
  if (inp.tag === 'select' && inp.options?.length) {
    const nonEmpty = inp.options.find(o => o && !/select|choose|all/i.test(o)) || inp.options[0];
    return nonEmpty;
  }
  if (/search|query|find/.test(sig) || inp.type === 'search') return presets.search || 'test';
  if (/symbol|ticker|stock/.test(sig)) return presets.symbol || 'RELIANCE';
  if (/roll/.test(sig)) return presets.rollNumber || '105';
  if (/class|grade/.test(sig)) return presets.class || '10';
  if (/subject|course/.test(sig)) return presets.subject || 'Mathematics';
  if (/qty|quantity|count|amount/.test(sig) || inp.type === 'number') return presets.quantity || '2';
  if (/email/.test(sig) || inp.type === 'email') return presets.email || 'qa.tester@example.test';
  if (/name/.test(sig)) return presets.name || 'QA Tester';
  if (/address/.test(sig)) return presets.address || '123 Test Street';
  return presets.search || 'QA Test';
}

async function generateCategoryTestData(page, category, inputs) {
  const snap = await snapshot(page);
  const presets = CATEGORY_TEST_DATA[category] || {};
  const prompt = `You are generating synthetic, realistic QA test data for a "${category}" website.
Page title: ${snap.title}
Page URL: ${snap.url}
Category presets: ${JSON.stringify(presets)}
Detected inputs: ${JSON.stringify(inputs)}
Generate valid synthetic test values matching each field's label/type and the "${category}" domain.
Set "submitSearch": true ONLY if there is a safe search/filter/lookup input (never for payments/checkout/trades/deletes).
Return JSON only: {"values":[{"idx":0,"value":"..."}],"submitSearch":false}`;

  try {
    const plan = extractJson(await askLLM([
      { role: 'system', content: 'Output valid JSON only with category-appropriate synthetic QA test values.' },
      { role: 'user', content: prompt }
    ], 0.1));
    if (Array.isArray(plan.values) && plan.values.length) return plan;
  } catch {}

  return {
    values: inputs.map(inp => ({ idx: inp.idx, value: deterministicFieldValue(inp, category) })),
    submitSearch: inputs.some(i => i.type === 'search' || /search|filter|query|symbol|roll/i.test(`${i.placeholder} ${i.label} ${i.name}`))
  };
}

/**
 * Runs autonomous functional tests on a page (inputs/search, dropdowns, tabs/expandables)
 * with RetryManager, post-action cross-check verification, JSON script recording, and network/API correlation.
 */
async function runPageFunctionalTests(page, { dir, stepNum, category, networkEvents, allowThirdAttempt = false, onActivity }) {
  const pageUrl = page.url();
  const pagePath = (() => { try { return new URL(pageUrl).pathname; } catch { return '/'; } })();
  const generatedCases = [];
  const recordedActions = [];

  // 1. Discover fillable non-sensitive inputs & selects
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

    return [...document.querySelectorAll('input,textarea,select')]
      .filter(el => {
        if (!isVisible(el) || el.disabled || el.readOnly) return false;
        const t = (el.getAttribute('type') || 'text').toLowerCase();
        if (['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image', 'checkbox', 'radio'].includes(t)) return false;
        const sig = `${el.name || ''} ${el.id || ''} ${el.getAttribute('aria-label') || ''} ${el.getAttribute('placeholder') || ''}`;
        if (/password|passwd|pwd|secret|token|cvv|cvc|ssn|pin|credit|card/i.test(sig)) return false;
        return true;
      })
      .slice(0, 5)
      .map((el, idx) => {
        const tag = el.tagName.toLowerCase();
        const labelEl = el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : el.closest('label');
        const options = tag === 'select' ? [...el.options].slice(0, 12).map(o => clean(o.text || o.value, 60)) : undefined;
        const rect = el.getBoundingClientRect();
        return {
          idx,
          tag,
          type: (el.getAttribute('type') || 'text').toLowerCase(),
          name: clean(el.getAttribute('name'), 60),
          placeholder: clean(el.getAttribute('placeholder'), 80),
          ariaLabel: clean(el.getAttribute('aria-label'), 80),
          label: clean(labelEl?.innerText, 80),
          selector: buildSelector(el),
          coordinates: { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) },
          options
        };
      })
      .filter(x => x.selector || x.placeholder || x.ariaLabel || x.label);
  });

  const formInteractions = [];
  let formBeforeShot = null;
  let formAfterShot = null;

  if (inputs.length > 0) {
    const plan = await generateCategoryTestData(page, category, inputs);
    const beforeCap = await capture(page, dir, `tab-${stepNum}-form`, 'before');
    formBeforeShot = beforeCap.screenshot;

    for (const item of (plan.values || [])) {
      const inp = inputs.find(x => x.idx === item.idx);
      if (!inp || item.value === undefined || item.value === null) continue;
      const fieldLabel = inp.label || inp.placeholder || inp.ariaLabel || inp.name || inp.selector;
      const safety = classifyActionSafety(fieldLabel, inp.tag);
      if (safety === 'destructive' || safety === 'sensitive') continue;

      if (onActivity) onActivity({ action: `Testing ${inp.tag}: ${fieldLabel}`, element: fieldLabel });

      const target = inp.selector
        ? { selector: inp.selector }
        : inp.placeholder
          ? { placeholder: inp.placeholder }
          : inp.label
            ? { label: inp.label }
            : { role: 'textbox', name: inp.ariaLabel };

      const netStart = networkEvents.length;
      const beforeUrl = page.url();
      const beforeTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);

      const execRes = await executeWithRetry(async () => {
        const loc = await resolveLocator(page, target);
        let readBack = '';
        if (inp.tag === 'select') {
          try { await loc.selectOption(String(item.value), { timeout: 6000 }); }
          catch { await loc.selectOption({ label: String(item.value) }, { timeout: 6000 }); }
          readBack = await loc.evaluate(el => el.options?.[el.selectedIndex]?.text || el.value || '').catch(() => '');
        } else {
          await loc.fill(String(item.value), { timeout: 6000 });
          readBack = await loc.inputValue({ timeout: 3000 }).catch(() => '');
        }
        const isSearch = plan.submitSearch && (inp.type === 'search' || /search|filter|query|symbol|roll/i.test(fieldLabel));
        if (isSearch) {
          await loc.press('Enter', { timeout: 5000 }).catch(() => {});
          await page.waitForTimeout(800);
        }
        return { submitted: isSearch, readBack };
      }, { safety, allowThirdAttempt });

      await page.waitForTimeout(400);
      const correlatedApis = networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType));
      const failedApi = correlatedApis.find(a => a.outcome === 'failed' || a.responseStatus >= 400);
      const afterUrl = page.url();
      const afterTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);

      // Cross-check: verify filled/selected value actually persisted
      const expectedStr = String(item.value).trim();
      const readBackStr = String(execRes.result?.readBack || '').trim();
      const valueVerified = execRes.passed && (readBackStr.toLowerCase().includes(expectedStr.toLowerCase()) || expectedStr.toLowerCase().includes(readBackStr.toLowerCase()) && readBackStr.length > 0);
      const crossCheck = {
        verified: valueVerified && !failedApi,
        missed: !valueVerified,
        method: inp.tag === 'select' ? 'select-readback' : 'input-value-readback',
        expectedValue: expectedStr,
        actualValue: readBackStr,
        reason: valueVerified ? `Verified "${readBackStr}" persisted in ${fieldLabel}` : `Missed/cleared: expected "${expectedStr}", got "${readBackStr}"`
      };

      const passed = execRes.passed && !failedApi && valueVerified;
      const failureType = !passed ? classifyFailureType(execRes.lastError || new Error(crossCheck.reason), correlatedApis) : null;

      formInteractions.push({
        field: fieldLabel,
        value: expectedStr,
        outcome: passed ? 'filled' : 'failed',
        submitted: !!execRes.result?.submitted,
        crossCheck,
        retryCount: execRes.retryCount,
        error: execRes.lastError?.message || (!valueVerified ? crossCheck.reason : failedApi ? `API ${failedApi.target} returned ${failedApi.responseStatus}` : undefined)
      });

      recordedActions.push({
        action: inp.tag === 'select' ? 'select' : 'fill',
        url: pageUrl,
        label: fieldLabel,
        target,
        selector: inp.selector,
        value: expectedStr,
        submit: !!execRes.result?.submitted,
        coordinates: inp.coordinates,
        expected: `${fieldLabel} accepts "${expectedStr}"`
      });

      generatedCases.push({
        name: inp.tag === 'select' ? `Select option on ${fieldLabel}` : `Input / Search on ${fieldLabel}`,
        page: pagePath,
        pageUrl,
        feature: inp.tag === 'select' ? 'Dropdown / Filter' : 'Search / Form Input',
        element: fieldLabel,
        actionType: inp.tag === 'select' ? 'select' : 'fill',
        preconditions: [`${pageUrl} is loaded and ${fieldLabel} is visible`],
        testData: expectedStr,
        steps: [
          `Locate ${fieldLabel}`,
          `${inp.tag === 'select' ? 'Select' : 'Enter'} "${expectedStr}"`,
          'Cross-check field value persisted',
          ...(execRes.result?.submitted ? ['Submit search/filter', 'Wait for API and UI update'] : [])
        ],
        expectedResult: failedApi ? 'Triggered API should return HTTP 2xx and update UI.' : `${fieldLabel} accepts "${expectedStr}" and cross-check confirms value persisted.`,
        actualResult: passed
          ? `Cross-check VERIFIED ("${readBackStr}")${correlatedApis.length ? `; triggered ${correlatedApis.length} API call(s) (HTTP ${correlatedApis[0].responseStatus})` : ''}${afterUrl !== beforeUrl ? `; navigated to ${afterUrl}` : afterTextLen !== beforeTextLen ? '; UI content updated' : ''}.`
          : `${failureType}: ${execRes.lastError?.message || crossCheck.reason}`,
        status: passed ? 'PASSED' : 'FAILED',
        crossCheck,
        keywords: [inp.tag === 'select' ? 'Dropdown' : 'Input', fieldLabel, expectedStr, crossCheck.verified ? 'VERIFIED' : 'MISSED', ...(correlatedApis[0] ? [`HTTP ${correlatedApis[0].responseStatus}`] : [])],
        beforeObservation: `Field ${fieldLabel} ready on ${beforeUrl}`,
        retryCount: execRes.retryCount,
        apiInfo: correlatedApis[0] ? { endpoint: correlatedApis[0].target, status: correlatedApis[0].responseStatus, durationMs: correlatedApis[0].durationMs } : null,
        failureExplanation: passed ? null : `${failureType} (${crossCheck.reason})`,
        evidence: { attempts: execRes.attempts, beforeScreenshot: formBeforeShot }
      });
    }

    const afterCap = await capture(page, dir, `tab-${stepNum}-form`, 'after');
    formAfterShot = afterCap.screenshot;
    generatedCases.forEach(tc => { if (tc.evidence) tc.evidence.afterScreenshot = formAfterShot; });
  }

  // 2. Test expandable / accordion / modal triggers if present (visible & safe read-only) with cross-check
  const expandables = await page.evaluate(() => {
    const clean = (v, n = 60) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isVisible = el => {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    return [...document.querySelectorAll('details > summary, [aria-expanded="false"]')]
      .filter(isVisible)
      .slice(0, 2)
      .map((el, i) => {
        const rect = el.getBoundingClientRect();
        return {
          idx: i,
          name: clean(el.innerText || el.getAttribute('aria-label'), 60) || `Expandable #${i + 1}`,
          selector: el.id ? `#${CSS.escape(el.id)}` : '',
          coordinates: { x: Math.round(rect.left + rect.width / 2), y: Math.round(rect.top + rect.height / 2) }
        };
      });
  });

  for (const exp of expandables) {
    const safety = classifyActionSafety(exp.name, 'click');
    if (safety === 'destructive') continue;
    const beforeState = await page.evaluate(() => ({
      url: location.href,
      textLen: (document.body?.innerText || '').length,
      expandedCount: document.querySelectorAll('[aria-expanded="true"], details[open]').length
    })).catch(() => ({}));
    const netStart = networkEvents.length;

    const execRes = await executeWithRetry(async () => {
      const loc = await resolveLocator(page, exp.selector ? { selector: exp.selector } : { text: exp.name });
      await loc.click({ timeout: 5000 });
      await page.waitForTimeout(300);
    }, { safety, allowThirdAttempt });

    const afterState = await page.evaluate(() => ({
      url: location.href,
      textLen: (document.body?.innerText || '').length,
      expandedCount: document.querySelectorAll('[aria-expanded="true"], details[open]').length
    })).catch(() => ({}));
    const apisTriggered = networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType)).length;

    const changed = afterState.url !== beforeState.url || afterState.expandedCount !== beforeState.expandedCount || Math.abs((afterState.textLen || 0) - (beforeState.textLen || 0)) > 5 || apisTriggered > 0;
    const crossCheck = {
      verified: execRes.passed && changed,
      missed: execRes.passed && !changed,
      method: 'dom-state-diff',
      reason: !execRes.passed ? 'Click threw error' : changed ? 'DOM/expanded state/URL/API changed after click' : 'Click completed but no DOM, URL, or API change observed (possible missed/unresponsive control)'
    };

    recordedActions.push({
      action: 'click',
      url: pageUrl,
      label: exp.name,
      target: exp.selector ? { selector: exp.selector } : { text: exp.name },
      selector: exp.selector,
      coordinates: exp.coordinates,
      expected: `Clicking ${exp.name} updates UI state`
    });

    const passed = execRes.passed && changed;
    generatedCases.push({
      name: `Toggle expandable: ${exp.name}`,
      page: pagePath,
      pageUrl,
      feature: 'Expandable / Accordion',
      element: exp.name,
      actionType: 'click',
      preconditions: [`${pageUrl} is loaded`],
      testData: null,
      steps: [`Locate "${exp.name}"`, 'Click to expand/toggle', 'Cross-check DOM/expanded state changed'],
      expectedResult: 'Component toggles open cleanly and updates DOM state.',
      actualResult: passed ? `Cross-check VERIFIED: ${crossCheck.reason}` : `Failed: ${execRes.lastError?.message || crossCheck.reason}`,
      status: passed ? 'PASSED' : 'FAILED',
      crossCheck,
      keywords: ['Click', exp.name, crossCheck.verified ? 'VERIFIED' : 'MISSED'],
      beforeObservation: `Expanded count=${beforeState.expandedCount} on ${beforeState.url}`,
      retryCount: execRes.retryCount,
      failureExplanation: passed ? null : (execRes.lastError?.message || crossCheck.reason)
    });
  }

  return {
    formResult: {
      tested: formInteractions.length > 0,
      reason: formInteractions.length ? undefined : 'No fillable non-sensitive inputs found on this page.',
      beforeScreenshot: formBeforeShot,
      afterScreenshot: formAfterShot,
      interactions: formInteractions
    },
    generatedCases,
    recordedActions
  };
}

module.exports = {
  CATEGORY_TEST_DATA,
  classifyActionSafety,
  classifyFailureType,
  executeWithRetry,
  generateCategoryTestData,
  runPageFunctionalTests
};
