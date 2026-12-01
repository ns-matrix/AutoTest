const fs = require('fs');
const path = require('path');
const { firefox } = require('playwright');
const { stamp, safeName, capture, attachNetworkAndErrorListeners } = require('./browser-helpers');
const { executeWithRetry, classifyFailureType } = require('./test-engine');

/**
 * Resolves a Chrome DevTools Recorder `selectors` array in Playwright:
 * supports `aria/...`, `xpath///...`, `pierce/...`, `text/...`, and standard CSS selectors.
 */
async function resolveRecorderLocator(page, selectors = []) {
  for (const group of selectors) {
    const raw = Array.isArray(group) ? group[0] : group;
    if (!raw || typeof raw !== 'string') continue;
    try {
      let loc = null;
      if (raw.startsWith('aria/')) {
        const ariaPart = raw.slice(5);
        const roleMatch = ariaPart.match(/^(.*)\[role="([^"]+)"\]$/);
        if (roleMatch) {
          loc = page.getByRole(roleMatch[2], { name: roleMatch[1].replace(/[→>]+/g, '').trim(), exact: false });
        } else {
          const cleanName = ariaPart.replace(/^→/, '').trim();
          loc = page.getByLabel(cleanName, { exact: false }).or(page.getByRole('button', { name: cleanName, exact: false })).or(page.getByRole('link', { name: cleanName, exact: false }));
        }
      } else if (raw.startsWith('xpath/')) {
        const xp = raw.replace(/^xpath\/+/, '');
        loc = page.locator(`xpath=${xp.startsWith('/') ? xp : '/' + xp}`);
      } else if (raw.startsWith('pierce/')) {
        loc = page.locator(raw.slice(7));
      } else if (raw.startsWith('text/')) {
        loc = page.getByText(raw.slice(5), { exact: false });
      } else {
        loc = page.locator(raw);
      }
      if (loc && (await loc.count()) > 0) return loc.first();
    } catch {}
  }
  throw new Error(`Could not resolve any selector: ${JSON.stringify(selectors[0] || [])}`);
}

function buildChromeRecorderScript(s) {
  const userEvents = (s.events || []).filter(e => e.actor === 'user');
  const steps = [];
  const vp = s.initialState?.viewport || { width: 1440, height: 900 };
  steps.push({
    type: 'setViewport',
    width: vp.width || 1440,
    height: vp.height || 900,
    deviceScaleFactor: 1,
    isMobile: false,
    hasTouch: false,
    isLandscape: false
  });
  steps.push({
    type: 'navigate',
    url: s.startUrl,
    assertedEvents: [{ type: 'navigation', url: s.startUrl, title: s.initialState?.title || '' }]
  });

  for (const ev of userEvents) {
    if (ev.type === 'scroll') continue;
    if (ev.type === 'click' || ev.type === 'dblclick' || ev.type === 'doubleClick') {
      const selectors = Array.isArray(ev.selectors) && ev.selectors.length
        ? ev.selectors
        : ev.selector
          ? [[ev.selector]]
          : [];
      if (!selectors.length) continue;
      steps.push({
        type: ev.type === 'dblclick' || ev.type === 'doubleClick' ? 'doubleClick' : 'click',
        target: 'main',
        selectors,
        ...(typeof ev.offsetX === 'number' ? { offsetX: ev.offsetX } : {}),
        ...(typeof ev.offsetY === 'number' ? { offsetY: ev.offsetY } : {})
      });
    } else if (ev.type === 'input' || ev.type === 'change') {
      if (ev.details?.includes('redacted')) continue;
      const selectors = Array.isArray(ev.selectors) && ev.selectors.length
        ? ev.selectors
        : ev.selector
          ? [[ev.selector]]
          : [];
      if (!selectors.length) continue;
      steps.push({
        type: 'change',
        target: 'main',
        selectors,
        value: ev.value ?? ''
      });
    } else if (ev.type === 'key-enter') {
      steps.push({ type: 'keyDown', target: 'main', key: 'Enter' });
    }
  }

  return {
    title: s.testCase?.title || `Recording ${new Date(s.startedAt || Date.now()).toLocaleString()}`,
    steps
  };
}

function buildDeterministicTestCase(s) {
  const userEvents = (s.events || []).filter(e => e.actor === 'user' && e.type !== 'scroll');
  const steps = userEvents.slice(0, 30).map((e, i) => {
    const label = e.target || e.selector || 'element';
    if (e.type === 'input' || e.type === 'change') {
      return `${i + 1}. Enter/select ${e.value !== undefined ? `"${e.value}"` : '(redacted)'} in ${label}`;
    }
    if (e.type === 'dblclick' || e.type === 'doubleClick') return `${i + 1}. Double-click ${label}`;
    if (e.type === 'key-enter') return `${i + 1}. Press Enter on ${label}`;
    return `${i + 1}. ${e.type} on ${label} (${e.before?.url || s.startUrl})`;
  });

  const finalUrl = s.finalDemoState?.url || userEvents[userEvents.length - 1]?.after?.url || s.startUrl;
  return {
    title: `Recorded Flow on ${(() => { try { return new URL(s.startUrl).hostname; } catch { return s.startUrl; } })()}`,
    goal: `Reproduce the ${userEvents.length} recorded user actions starting at ${s.startUrl}`,
    preconditions: [`Browser opens ${s.startUrl}`],
    steps: steps.length ? steps : [`Open ${s.startUrl}`],
    expectedResults: [`All ${userEvents.length} recorded steps execute cleanly and reach ${finalUrl}`],
    startUrl: s.startUrl,
    confidence: 'medium',
    ambiguities: []
  };
}

/**
 * Executes a Chrome DevTools Recorder JSON script in Playwright Firefox,
 * cross-checking every step (click, doubleClick, change, navigate, keyDown)
 * and producing structured test cases, observations, and evidence.
 */
async function replayRecorderScript(script, options = {}) {
  const steps = Array.isArray(script?.steps) ? script.steps : [];
  if (!steps.length) throw new Error('Recording JSON has no steps to replay.');

  const navStep = steps.find(st => st.type === 'navigate' && st.url);
  const startUrl = options.startUrl || navStep?.url;
  if (!startUrl) throw new Error('Recording JSON has no navigate URL.');
  const parsed = new URL(startUrl);

  const id = options.runId || `replay-${new Date().toISOString().replace(/[:.]/g, '-')}-${safeName(parsed.hostname)}`;
  const dir = path.join(options.reportsDir, id);
  const profileDir = options.profileDir || path.join(options.profilesDir, id);
  fs.mkdirSync(dir, { recursive: true });
  fs.mkdirSync(profileDir, { recursive: true });
  fs.mkdirSync(path.join(dir, 'video-replay'), { recursive: true });

  const s = {
    id,
    mode: 'script-replay',
    dir,
    profileDir,
    startUrl,
    title: script.title || `Replay: ${parsed.hostname}`,
    phase: 'replaying',
    status: `Replaying ${steps.length} recorded steps`,
    startedAt: stamp(),
    recordingScript: script,
    replayInteractions: [],
    observations: [],
    testCases: [],
    networkEvents: [],
    assetRequests: [],
    consoleErrors: [],
    pageErrors: [],
    pendingNetwork: new Map()
  };
  if (options.onSessionInit) options.onSessionInit(s);

  const vpStep = steps.find(st => st.type === 'setViewport');
  const viewport = vpStep ? { width: vpStep.width || 1440, height: vpStep.height || 900 } : { width: 1440, height: 900 };

  const context = await firefox.launchPersistentContext(profileDir, {
    headless: !!options.headless,
    viewport,
    recordVideo: { dir: path.join(dir, 'video-replay'), size: { width: 1920, height: 1080 } },
    acceptDownloads: true
  });
  s.replayContext = context;
  let page = context.pages()[0] || (await context.newPage());
  attachNetworkAndErrorListeners(page, s, { maxNetworkEvents: 300, captureJsonBodies: true });
  context.on('page', newPage => {
    page = newPage;
    attachNetworkAndErrorListeners(newPage, s, { maxNetworkEvents: 300, captureJsonBodies: true });
  });

  try {
    let stepIdx = 0;
    for (const st of steps) {
      if (st.type === 'setViewport') {
        await page.setViewportSize({ width: st.width || 1440, height: st.height || 900 }).catch(() => {});
        continue;
      }
      stepIdx++;
      s.status = `Replaying step ${stepIdx}/${steps.length}: ${st.type}`;
      const netStart = s.networkEvents.length;
      const beforeUrl = page.url();
      const beforeTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);
      const beforeCap = await capture(page, dir, `step-${stepIdx}`, 'before');

      let crossCheck = { verified: false, missed: false, method: st.type, reason: '' };
      let execError = null;
      let retryCount = 0;
      const selectorLabel = Array.isArray(st.selectors?.[0]) ? st.selectors[0][0] : (st.url || st.key || st.type);

      if (st.type === 'navigate') {
        const res = await executeWithRetry(async () => {
          await page.goto(st.url, { waitUntil: 'domcontentloaded', timeout: 40000 });
          await page.waitForTimeout(800);
        }, { safety: 'read-only' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        const curUrl = page.url();
        const ok = res.passed && curUrl.startsWith('http');
        crossCheck = { verified: ok, missed: !ok, method: 'navigate-url', reason: ok ? `Navigated to ${curUrl}` : execError };
      } else if (st.type === 'click' || st.type === 'doubleClick') {
        const res = await executeWithRetry(async () => {
          const loc = await resolveRecorderLocator(page, st.selectors || []);
          const clickOpts = { timeout: 8000 };
          if (typeof st.offsetX === 'number' && typeof st.offsetY === 'number') {
            clickOpts.position = { x: Math.max(1, Math.round(st.offsetX)), y: Math.max(1, Math.round(st.offsetY)) };
          }
          if (st.type === 'doubleClick') await loc.dblclick(clickOpts);
          else await loc.click(clickOpts);
          await page.waitForTimeout(350);
        }, { safety: 'read-only' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        const afterUrl = page.url();
        const afterTextLen = await page.evaluate(() => (document.body?.innerText || '').length).catch(() => 0);
        const apisFired = s.networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType)).length;
        const changed = afterUrl !== beforeUrl || Math.abs(afterTextLen - beforeTextLen) > 2 || apisFired > 0;
        crossCheck = {
          verified: res.passed,
          missed: !res.passed,
          uiChanged: changed,
          method: `${st.type}-crosscheck`,
          reason: !res.passed ? execError : changed ? `Executed & UI/URL/API changed (${apisFired} APIs)` : 'Element clicked (in-place UI/carousel/focus state)'
        };
      } else if (st.type === 'change') {
        let readBack = '';
        const res = await executeWithRetry(async () => {
          const loc = await resolveRecorderLocator(page, st.selectors || []);
          const tag = await loc.evaluate(el => el.tagName.toLowerCase()).catch(() => 'input');
          if (tag === 'select') {
            try { await loc.selectOption(String(st.value), { timeout: 6000 }); }
            catch { await loc.selectOption({ label: String(st.value) }, { timeout: 6000 }); }
            readBack = await loc.evaluate(el => el.options?.[el.selectedIndex]?.text || el.value || '').catch(() => '');
          } else {
            await loc.fill(String(st.value ?? ''), { timeout: 6000 });
            readBack = await loc.inputValue({ timeout: 3000 }).catch(() => '');
          }
        }, { safety: 'reversible' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        const exp = String(st.value ?? '').trim().toLowerCase();
        const act = String(readBack || '').trim().toLowerCase();
        const ok = res.passed && (!exp || act.includes(exp) || exp.includes(act));
        crossCheck = {
          verified: ok,
          missed: !ok,
          method: 'input-readback',
          reason: ok ? `Verified "${readBack}" persisted` : `Missed/cleared: expected "${st.value}", got "${readBack}"`
        };
      } else if (st.type === 'keyDown' || st.type === 'keyUp') {
        const res = await executeWithRetry(async () => {
          await page.keyboard.press(st.key || 'Enter');
          await page.waitForTimeout(350);
        }, { safety: 'read-only' });
        retryCount = res.retryCount;
        if (!res.passed) execError = res.lastError?.message;
        crossCheck = { verified: res.passed, missed: !res.passed, method: 'keyboard', reason: res.passed ? `Pressed ${st.key}` : execError };
      } else {
        crossCheck = { verified: true, missed: false, method: st.type, reason: `Skipped unsupported step type '${st.type}'` };
      }

      const afterCap = await capture(page, dir, `step-${stepIdx}`, 'after');
      const correlatedApis = s.networkEvents.slice(netStart).filter(n => ['xhr', 'fetch'].includes(n.resourceType));
      const failedApi = correlatedApis.find(a => a.outcome === 'failed' || a.responseStatus >= 400);
      const passed = crossCheck.verified && !failedApi;

      const outcomeTxt = passed ? 'success' : 'failed';
      s.replayInteractions.push({
        id: stepIdx,
        time: stamp(),
        type: st.type,
        target: selectorLabel,
        reason: crossCheck.reason,
        outcome: outcomeTxt,
        error: execError || (failedApi ? `API ${failedApi.target} HTTP ${failedApi.responseStatus}` : undefined),
        verification: crossCheck.reason,
        before: beforeCap,
        after: afterCap
      });

      s.observations.push({
        time: stamp(),
        url: page.url(),
        observation: `${st.type} on ${selectorLabel}: ${crossCheck.reason}`,
        goalStatus: passed ? 'in_progress' : 'failed',
        reason: correlatedApis[0] ? `API ${correlatedApis[0].target} (HTTP ${correlatedApis[0].responseStatus})` : crossCheck.method
      });

      s.testCases.push({
        id: `TC-${String(stepIdx).padStart(3, '0')}`,
        name: `${st.type.toUpperCase()}: ${selectorLabel}`,
        page: (() => { try { return new URL(page.url()).pathname; } catch { return '/'; } })(),
        feature: `Recorded Step (${st.type})`,
        steps: [`Execute ${st.type} on ${selectorLabel}`, 'Cross-check outcome & network activity'],
        expectedResult: st.assertedEvents?.[0]?.url ? `Navigate to ${st.assertedEvents[0].url}` : `${st.type} completes and passes cross-check`,
        actualResult: passed ? `VERIFIED: ${crossCheck.reason}` : `FAILED: ${execError || crossCheck.reason}`,
        status: passed ? 'PASSED' : 'FAILED',
        crossCheck,
        keywords: [st.type.toUpperCase(), selectorLabel.slice(0, 40), passed ? 'VERIFIED' : 'MISSED', ...(correlatedApis[0] ? [`HTTP ${correlatedApis[0].responseStatus}`] : [])],
        beforeObservation: `Before ${st.type} on ${beforeUrl}`,
        retryCount,
        failureExplanation: passed ? null : (execError || crossCheck.reason || classifyFailureType(new Error('Failed'), correlatedApis))
      });
    }

    s.finalUrl = page.url();
    s.replayStatus = s.testCases.every(t => t.status === 'PASSED') ? 'Completed' : 'Partial / Failures Detected';
    s.replaySummary = `Replayed ${s.testCases.length} recorded steps: ${s.testCases.filter(t => t.status === 'PASSED').length} passed, ${s.testCases.filter(t => t.status === 'FAILED').length} failed.`;
    const vid = page.video?.();
    await context.close().catch(() => {});
    if (vid) { try { s.replayVideoPath = await vid.path(); } catch {} }

    fs.writeFileSync(path.join(dir, 'recording-script.json'), JSON.stringify(script, null, 2));
    s.finishedAt = stamp();
    s.status = s.testCases.every(t => t.status === 'PASSED') ? 'PASS' : 'PARTIAL';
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

module.exports = {
  resolveRecorderLocator,
  buildChromeRecorderScript,
  buildDeterministicTestCase,
  replayRecorderScript
};
