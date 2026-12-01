require('dotenv').config();
const express = require('express');
const path = require('path');
const fs = require('fs');
const { firefox } = require('playwright'); // Playwright controls the Firefox engine

const { getLLMConfig, setLLMConfig, extractJson, askLLM } = require('./lib/llm');
const {
  stamp,
  safeName,
  safeUrl,
  snapshot,
  capture,
  performAction,
  compareStates,
  attachNetworkAndErrorListeners
} = require('./lib/browser-helpers');
const { runAutotest, runRetestFromScript } = require('./lib/autotest');
const { makeReport, makeAutotestReport } = require('./lib/reports');
const { ensureStore } = require('./lib/store');

const app = express();
app.use(express.json({ limit: '3mb' }));
app.use(express.static(path.join(__dirname, 'public')));

const PORT = Number(process.env.PORT || 3030);
const MAX_STEPS = Math.min(Number(process.env.MAX_STEPS || 35), 80);
const OBSERVATION_INTERVAL_MS = Math.max(Number(process.env.OBSERVATION_INTERVAL_MS || 800), 250);
const MAX_RECORDED_EVENTS = Math.min(Number(process.env.MAX_RECORDED_EVENTS || 300), 1000);
const HEADLESS_REPLAY = String(process.env.HEADLESS_REPLAY || 'false').toLowerCase() === 'true';

const reportsDir = path.join(__dirname, 'reports');
const profilesDir = path.join(__dirname, 'browser-profiles');
const registryFile = path.join(__dirname, 'tasks.json');
fs.mkdirSync(reportsDir, { recursive: true });
fs.mkdirSync(profilesDir, { recursive: true });

let session = null;

function saveTaskRegistry(entry) {
  let registry = [];
  try { registry = JSON.parse(fs.readFileSync(registryFile, 'utf8')); } catch {}
  const normalizeGoal = v => String(v || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const goalKey = normalizeGoal(entry.goal || entry.title);
  const canonicalUrl = safeUrl(entry.startUrl).toLowerCase();
  let task = registry.find(t => t.url === canonicalUrl && t.goalKey === goalKey && (t.mode || 'record') === (entry.mode || 'record'));
  if (!task) {
    task = {
      taskId: `task-${Date.now()}`,
      mode: entry.mode || 'record',
      url: canonicalUrl,
      goalKey,
      title: entry.title || 'Recorded workflow',
      goal: entry.goal || '',
      createdAt: entry.finishedAt,
      runs: []
    };
    registry.push(task);
  }
  if (!task.runs.some(run => run.runId === entry.runId)) {
    task.runs.push({
      runId: entry.runId,
      report: `reports/${entry.runId}/report.html`,
      createdAt: entry.finishedAt,
      status: entry.status
    });
  }
  fs.writeFileSync(registryFile, JSON.stringify(registry, null, 2));
  return task.taskId;
}

async function recordUserEvent(activePage, event) {
  const s = session;
  if (!s || s.phase !== 'recording' || s.events.length >= MAX_RECORDED_EVENTS) return;
  const eventType = event.type || 'interaction';
  const target = event.target || '';
  const signature = `${eventType}::${target}::${event.value ?? ''}`;
  const now = Date.now();
  if (s.lastEventSignature === signature && now - (s.lastEventAtMs || 0) < 450) {
    s.eventQueueCount = Math.max(0, s.eventQueueCount - 1);
    return;
  }
  s.lastEventSignature = signature;
  s.lastEventAtMs = now;
  s.page = activePage;

  const id = ++s.eventSeq;
  const item = {
    id,
    time: event.time || stamp(),
    actor: 'user',
    type: eventType,
    target,
    selector: event.selector || '',
    value: event.value,
    details: event.details || '',
    outcome: 'recorded',
    before: null,
    after: null
  };
  item.before = await capture(activePage, s.dir, id, 'before', event.preDom || null);
  await new Promise(r => setTimeout(r, 350));
  item.after = await capture(activePage, s.dir, id, 'after');
  s.events.push(item);
  s.lastEventAt = stamp();
  s.eventQueueCount = Math.max(0, s.eventQueueCount - 1);
}

async function startRecording(url) {
  if (session && !['complete', 'failed'].includes(session.phase)) {
    throw new Error('A recording, replay, or autotest session is already active.');
  }
  let parsed;
  try { parsed = new URL(url); } catch { throw new Error('Enter a valid URL including https://'); }
  if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Only HTTP and HTTPS websites are allowed.');

  const id = `${new Date().toISOString().replace(/[:.]/g, '-')}-${safeName(parsed.hostname)}`;
  const dir = path.join(reportsDir, id);
  const profileDir = path.join(profilesDir, id);
  fs.mkdirSync(dir, { recursive: true });
  fs.mkdirSync(profileDir, { recursive: true });
  fs.mkdirSync(path.join(dir, 'video-demo'), { recursive: true });

  const s = (session = {
    id,
    mode: 'record',
    dir,
    profileDir,
    startUrl: url,
    phase: 'starting',
    status: 'Recording your demonstration',
    events: [],
    replayInteractions: [],
    observations: [],
    networkEvents: [],
    consoleErrors: [],
    pageErrors: [],
    eventSeq: 0,
    eventQueueCount: 0,
    startedAt: stamp(),
    userGoal: '',
    testCase: null,
    analysis: null,
    browserContext: null,
    page: null,
    pendingNetwork: new Map()
  });

  const context = await firefox.launchPersistentContext(profileDir, {
    headless: false,
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: path.join(dir, 'video-demo'), size: { width: 1920, height: 1080 } },
    acceptDownloads: true
  });
  s.browserContext = context;

  await context.exposeBinding('__pwAgentRecordEvent', async ({ page: sourcePage }, ev) => {
    if (session !== s || s.phase !== 'recording' || s.events.length + s.eventQueueCount >= MAX_RECORDED_EVENTS) return;
    s.eventQueueCount++;
    s.eventQueue = (s.eventQueue || Promise.resolve())
      .then(() => recordUserEvent(sourcePage, ev))
      .catch(err => {
        s.recordingErrors = s.recordingErrors || [];
        s.recordingErrors.push(err.message);
        s.eventQueueCount = Math.max(0, s.eventQueueCount - 1);
      });
    await s.eventQueue;
  });

  await context.addInitScript(() => {
    window.__pwAgentRecording = true;
    const clean = (v, n = 700) => String(v || '').replace(/\s+/g, ' ').trim().slice(0, n);
    const isSensitive = el => {
      if (!el || !el.getAttribute) return false;
      const t = (el.getAttribute('type') || '').toLowerCase();
      if (t === 'password') return true;
      const sig = `${el.name || ''} ${el.id || ''} ${el.getAttribute('aria-label') || ''} ${el.getAttribute('placeholder') || ''}`;
      return /password|passwd|pwd|secret|token|cvv|cvc|ssn|pin|credit|card/i.test(sig);
    };
    const buildSelector = el => {
      if (!el || !el.tagName) return '';
      if (el.id) return `#${CSS.escape(el.id)}`;
      const testId = el.getAttribute('data-testid');
      if (testId) return `[data-testid="${testId.replace(/"/g, '\\"')}"]`;
      const name = el.getAttribute('name');
      const tag = el.tagName.toLowerCase();
      if (name) return `${tag}[name="${name.replace(/"/g, '\\"')}"]`;
      const aria = el.getAttribute('aria-label');
      if (aria) return `${tag}[aria-label="${aria.replace(/"/g, '\\"')}"]`;
      return '';
    };
    const resolveInteractive = el => {
      if (!el || !el.closest) return el;
      return el.closest('a,button,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],input,textarea,select,label,summary') || el;
    };
    const describe = el => {
      if (!el) return 'unknown';
      const tag = el.tagName?.toLowerCase() || 'element';
      const role = el.getAttribute?.('role');
      const label = el.getAttribute?.('aria-label');
      const name = el.getAttribute?.('name');
      const placeholder = el.getAttribute?.('placeholder');
      const text = clean(el.innerText || el.textContent, 100);
      return [tag, role && `role=${role}`, label && `aria=${label}`, name && `name=${name}`, placeholder && `placeholder=${placeholder}`, text && `text=${text}`]
        .filter(Boolean)
        .join(' | ')
        .slice(0, 260);
    };
    const preState = el => ({
      url: location.href,
      title: document.title,
      scrollX,
      scrollY,
      viewport: { width: innerWidth, height: innerHeight },
      text: clean(document.body?.innerText, 10000),
      activeElement: describe(document.activeElement),
      target: describe(el),
      elements: [...document.querySelectorAll('a,button,input,textarea,select,[role=button],[role=link],[role=tab]')]
        .slice(0, 90)
        .map((node, index) => ({
          index,
          tag: node.tagName.toLowerCase(),
          role: node.getAttribute('role'),
          label: clean(node.getAttribute('aria-label'), 100),
          name: clean(node.getAttribute('name'), 80),
          placeholder: clean(node.getAttribute('placeholder'), 100),
          text: clean(node.innerText || node.textContent, 120),
          type: clean(node.getAttribute('type'), 30),
          selector: buildSelector(node)
        }))
    });

    let lastScroll = 0;
    let inputTimer = null;
    let pendingInputPre = null;

    const send = (type, ev) => {
      const rawEl = ev?.target || document.documentElement;
      const el = type === 'click' ? resolveInteractive(rawEl) : rawEl;
      let value;
      let details = '';

      if (type === 'scroll') {
        details = `scrollX=${scrollX}, scrollY=${scrollY}`;
      } else if (type === 'input' || type === 'change') {
        if (isSensitive(el)) {
          details = 'Sensitive field value redacted';
        } else if (el.tagName === 'SELECT') {
          value = clean(el.options?.[el.selectedIndex]?.text || el.value, 160);
          details = `Selected "${value}"`;
        } else if (el.type === 'checkbox' || el.type === 'radio') {
          value = String(!!el.checked);
          details = `Checked=${!!el.checked}`;
        } else {
          value = clean(el.value, 200);
          details = `Entered "${value}"`;
        }
      } else if (type === 'click') {
        details = `button=${ev.button ?? 0}; detail=${ev.detail ?? 1}`;
      } else if (type === 'keydown') {
        details = `key=${ev.key}`;
      }

      const payload = {
        time: new Date().toISOString(),
        type,
        target: describe(el),
        selector: buildSelector(el),
        value,
        details,
        preDom: ev.preDom || preState(el)
      };
      try { window.__pwAgentRecordEvent?.(payload); } catch {}
    };

    document.addEventListener('click', e => send('click', e), true);
    document.addEventListener('change', e => send('change', e), true);
    document.addEventListener('keydown', e => {
      if (!pendingInputPre && e.target && ['INPUT', 'TEXTAREA'].includes(e.target.tagName)) {
        pendingInputPre = preState(e.target);
      }
    }, true);
    document.addEventListener('input', e => {
      clearTimeout(inputTimer);
      const target = e.target;
      const preDom = pendingInputPre || preState(target);
      inputTimer = setTimeout(() => {
        send('input', { target, preDom });
        pendingInputPre = null;
      }, 650);
    }, true);
    document.addEventListener('submit', e => send('form-submit-attempt', e), true);
    document.addEventListener('keydown', e => {
      if (['Enter', 'Tab', 'Escape'].includes(e.key)) send('key-' + e.key.toLowerCase(), e);
    }, true);
    window.addEventListener('scroll', () => {
      const now = Date.now();
      if (now - lastScroll > 650) {
        lastScroll = now;
        send('scroll', { target: document.documentElement });
      }
    }, { passive: true });
    window.addEventListener('hashchange', () => send('hash-navigation', { target: document.documentElement }), true);
    window.addEventListener('popstate', () => send('history-navigation', { target: document.documentElement }), true);
  });

  const attach = p => attachNetworkAndErrorListeners(p, s, { maxNetworkEvents: 150, captureJsonBodies: true });
  const page = context.pages()[0] || (await context.newPage());
  s.page = page;
  attach(page);
  context.on('page', newPage => {
    s.page = newPage;
    attach(newPage);
  });

  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.waitForTimeout(700);
  s.phase = 'recording';
  s.status = 'Recording user demonstration';
  s.initialState = await snapshot(page);
  return {
    id: s.id,
    phase: s.phase,
    startUrl: url,
    message: 'Recording started. Interact with the separate Firefox window; this dashboard remains available.'
  };
}

async function createTestCase(s) {
  const trace = s.events
    .filter(e => e.actor === 'user')
    .map(e => ({
      actor: 'user',
      time: e.time,
      type: e.type,
      target: e.target,
      selector: e.selector,
      value: e.value,
      details: e.details,
      outcome: e.outcome,
      beforeUrl: e.before?.url || e.before?.dom?.url,
      afterUrl: e.after?.url || e.after?.dom?.url,
      beforeText: (e.before?.text || e.before?.dom?.text || '').slice(0, 900),
      afterText: (e.after?.text || e.after?.dom?.text || '').slice(0, 900)
    }));

  const prompt = `You are a senior QA analyst converting a user's browser demonstration into a reusable test case.
Infer the user's INTENDED TASK and ordered semantic workflow from the observed interactions, non-sensitive input values, and before/after states.
Do not merely list raw clicks. Distinguish intentional actions from incidental scrolling. Never infer redacted password/secret values.
Return JSON only with schema:
{"title":"short test name","goal":"natural language task that reproduces the user's demonstrated outcome","preconditions":["..."],"steps":["ordered semantic test steps, with UI targets and non-sensitive values grounded in evidence"],"expectedResults":["observable outcomes that can be verified"],"startUrl":"...","confidence":"high|medium|low","ambiguities":["..."]}
Do not add destructive or irreversible actions.
START URL: ${s.startUrl}
INITIAL PAGE: ${JSON.stringify(s.initialState).slice(0, 4500)}
DEMONSTRATION TRACE: ${JSON.stringify(trace).slice(0, 26000)}
FINAL PAGE: ${JSON.stringify(s.finalDemoState || {}).slice(0, 4500)}`;

  return extractJson(
    await askLLM(
      [
        { role: 'system', content: 'You turn observed browser behaviour into precise, evidence-based QA test cases. Output valid JSON only.' },
        { role: 'user', content: prompt }
      ],
      0.05
    )
  );
}

async function replayTest(s) {
  s.phase = 'replaying';
  s.status = 'Replaying the demonstrated task with the LLM';
  fs.mkdirSync(path.join(s.dir, 'video-replay'), { recursive: true });
  const context = await firefox.launchPersistentContext(s.profileDir, {
    headless: HEADLESS_REPLAY,
    viewport: { width: 1440, height: 900 },
    recordVideo: { dir: path.join(s.dir, 'video-replay'), size: { width: 1920, height: 1080 } },
    acceptDownloads: true
  });
  s.replayContext = context;
  let page = context.pages()[0] || (await context.newPage());
  s.replayPage = page;
  page.setDefaultTimeout(12000);

  context.on('page', async newPage => {
    await newPage.waitForLoadState('domcontentloaded').catch(() => {});
    page = newPage;
    s.replayPage = newPage;
    page.setDefaultTimeout(12000);
  });

  await page.goto(s.startUrl, { waitUntil: 'domcontentloaded', timeout: 45000 }).catch(() => {});
  let current = await snapshot(page);
  const system = `You are a careful autonomous Playwright QA agent. Reproduce the demonstrated user's goal using the generated test case, the action history, and the CURRENT observed page.
Every turn: describe evidence-based observation, select exactly one next action, then wait for the next observation to verify.
JSON schema: {"observation":"...","goal_status":"in_progress|completed|blocked","reason":"...","next_action":{"type":"click|fill|type|select|press|check|uncheck|hover|scroll|goto|goBack|wait|done","target":{"role":"button|link|textbox|tab|combobox","name":"visible accessible name","selector":"optional css selector","placeholder":"optional","text":"optional"},"url":"...","value":"...","key":"Enter","amount":500,"ms":800}}.
Use accessible locators or exact selectors grounded in CURRENT OBSERVED PAGE. Never repeat a failed action unchanged. Do not purchase, pay, send, publish, delete, or accept legal terms. Use done if task complete or blocked.`;

  const goal = s.testCase.goal || s.testCase.title || 'Repeat the demonstrated browser task';
  const history = [];

  for (let i = 0; i < MAX_STEPS; i++) {
    const raw = await askLLM(
      [
        { role: 'system', content: system },
        {
          role: 'user',
          content: `DEMONSTRATED USER GOAL: ${goal}
GENERATED TEST CASE: ${JSON.stringify(s.testCase).slice(0, 6500)}
RECENT REPLAY HISTORY: ${JSON.stringify(history.slice(-6))}
ITERATION ${i + 1}/${MAX_STEPS}
CURRENT OBSERVED PAGE: ${JSON.stringify(current).slice(0, 15500)}
Choose the next single action.`
        }
      ],
      0.1
    );
    const d = extractJson(raw);
    s.observations.push({
      time: stamp(),
      url: current.url,
      observation: d.observation || '',
      goalStatus: d.goal_status || 'in_progress',
      reason: d.reason || ''
    });
    const a = d.next_action || { type: 'done' };
    if (a.type === 'done' || d.goal_status === 'completed' || d.goal_status === 'blocked') {
      s.replaySummary =
        d.observation || d.reason || (d.goal_status === 'completed' ? 'LLM marked the demonstrated goal complete.' : 'Replay stopped.');
      s.replayStatus = d.goal_status === 'blocked' ? 'Blocked for manual approval' : 'Completed';
      break;
    }

    const item = {
      id: s.replayInteractions.length + 1,
      time: stamp(),
      type: a.type,
      target: a.target ? JSON.stringify(a.target) : a.url || '',
      reason: d.reason || d.observation || '',
      outcome: 'pending'
    };
    item.before = await capture(page, s.dir, `replay-${item.id}`, 'before');
    try {
      await performAction(page, a);
      await page.waitForTimeout(OBSERVATION_INTERVAL_MS);
      item.after = await capture(page, s.dir, `replay-${item.id}`, 'after');
      const afterDom = item.after.dom || (await snapshot(page));
      item.outcome = 'success';
      item.verification = `Action executed. New URL: ${afterDom.url}; page title: ${afterDom.title}.`;
      history.push({ step: item.id, type: a.type, target: item.target, value: a.value, outcome: 'success', url: afterDom.url });
    } catch (err) {
      item.outcome = 'failed';
      item.error = err.message;
      item.after = await capture(page, s.dir, `replay-${item.id}`, 'after').catch(() => null);
      history.push({ step: item.id, type: a.type, target: item.target, outcome: 'failed', error: err.message });
      if (err.message.startsWith('Safety stop:')) {
        s.replayStatus = 'Blocked for manual approval';
        s.replaySummary = err.message;
        s.replayInteractions.push(item);
        break;
      }
    }
    s.replayInteractions.push(item);
    current = await snapshot(page);
    if (i === MAX_STEPS - 1) {
      s.replayStatus = 'Stopped at maximum iteration limit';
      s.replaySummary = 'Replay reached the configured iteration limit before the LLM declared completion.';
    }
  }

  if (!s.replayStatus) {
    s.replayStatus = 'Completed';
    s.replaySummary = 'Replay loop ended.';
  }
  s.finalUrl = page.url();
  s.finalState = await snapshot(page).catch(() => ({ url: page.url() }));
  await capture(page, s.dir, 'replay-final', 'after').catch(() => {});
  const replayVideo = page.video?.();
  await context.close().catch(() => {});
  if (replayVideo) {
    try { s.replayVideoPath = await replayVideo.path(); } catch {}
  }
}

async function finishSession() {
  const s = session;
  if (!s || s.phase !== 'recording') throw new Error('No active recording session.');
  if (s.finishStarted) throw new Error('This recording is already being finalized.');
  s.finishStarted = true;
  await new Promise(r => setTimeout(r, 750));
  s.phase = 'processing';
  s.status = 'Saving recording and generating a test case';
  await (s.eventQueue || Promise.resolve());
  s.finalDemoState = await snapshot(s.page).catch(() => ({ url: s.page?.url() }));
  await capture(s.page, s.dir, 'demo-final', 'after').catch(() => {});

  for (const [request, item] of [...s.pendingNetwork.entries()]) {
    item.outcome = 'pending-at-recording-stop';
    s.pendingNetwork.delete(request);
  }
  const demoVideo = s.page?.video?.();
  await s.browserContext.close().catch(() => {});
  if (demoVideo) {
    try { s.demoVideoPath = await demoVideo.path(); } catch {}
  }

  try {
    s.testCase = await createTestCase(s);
    fs.writeFileSync(path.join(s.dir, 'generated-test-case.json'), JSON.stringify(s.testCase, null, 2));
    await replayTest(s);
    s.phase = 'analyzing';
    s.status = 'Writing evidence-based LLM report';
    const reportPrompt = `Write an evidence-based QA report for a demonstrated browser workflow and its automatic replay. Compare the user's actual demonstration with the LLM replay. Return JSON: {"summary":"...","findings":["..."],"changes":["..."],"issues":["..."],"recommendations":["..."],"demoReplayComparison":"...","passFail":"PASS|PARTIAL|FAIL"}.
TEST CASE: ${JSON.stringify(s.testCase).slice(0, 6000)}
DEMO EVENTS: ${JSON.stringify(s.events.map(e => ({ type: e.type, target: e.target, details: e.details, beforeUrl: e.before?.url, afterUrl: e.after?.url }))).slice(0, 14000)}
REPLAY ACTIONS: ${JSON.stringify(s.replayInteractions.map(e => ({ type: e.type, target: e.target, outcome: e.outcome, error: e.error, verification: e.verification }))).slice(0, 10000)}
REPLAY STATUS: ${s.replayStatus}
FINAL PAGE: ${JSON.stringify(s.finalState).slice(0, 5000)}
BROWSER ERRORS: ${JSON.stringify({ console: s.consoleErrors || [], page: s.pageErrors || [], recording: s.recordingErrors || [] }).slice(0, 4000)}`;
    s.analysis = extractJson(
      await askLLM(
        [
          { role: 'system', content: 'You are a rigorous software QA report writer. Report only evidence-supported conclusions. Output valid JSON only.' },
          { role: 'user', content: reportPrompt }
        ],
        0.05
      )
    );
  } catch (err) {
    s.processingError = err.stack || err.message;
    if (!s.replaySummary) s.replaySummary = 'Replay/report pipeline encountered an error.';
  }

  s.finishedAt = stamp();
  s.status = s.analysis?.passFail || s.replayStatus || 'Finished';
  s.phase = 'complete';
  s.taskId = saveTaskRegistry({
    mode: 'record',
    runId: s.id,
    startUrl: s.startUrl,
    title: s.testCase?.title || 'Recorded workflow',
    goal: s.testCase?.goal || '',
    finishedAt: s.finishedAt,
    status: s.status
  });

  fs.writeFileSync(
    path.join(s.dir, 'session.json'),
    JSON.stringify(
      {
        id: s.id,
        mode: 'record',
        taskId: s.taskId,
        startUrl: s.startUrl,
        startedAt: s.startedAt,
        finishedAt: s.finishedAt,
        status: s.status,
        testCase: s.testCase,
        events: s.events.map(e => ({ ...e })),
        networkEvents: s.networkEvents || [],
        finalState: s.finalState,
        finalUrl: s.finalUrl,
        demoVideoPath: s.demoVideoPath,
        replayVideoPath: s.replayVideoPath,
        replaySummary: s.replaySummary,
        replayStatus: s.replayStatus,
        observations: s.observations,
        replayInteractions: s.replayInteractions,
        analysis: s.analysis,
        processingError: s.processingError
      },
      null,
      2
    )
  );
  fs.writeFileSync(path.join(s.dir, 'report.html'), makeReport(s), 'utf8');
  return s;
}

app.get('/api/health', async (_req, res) => {
  const cfg = getLLMConfig();
  let connected = false;
  try {
    const checkUrl =
      cfg.provider === 'ollama' ? `${cfg.baseUrl.replace(/\/$/, '')}/api/tags` : `${cfg.baseUrl.replace(/\/$/, '')}/models`;
    const h = cfg.apiKey ? { Authorization: `Bearer ${cfg.apiKey}` } : {};
    connected = (await fetch(checkUrl, { headers: h, signal: AbortSignal.timeout(4000) })).ok;
  } catch {}
  res.json({
    ok: true,
    port: PORT,
    llmConnected: connected,
    provider: cfg.provider,
    model: cfg.model,
    phase: session?.phase || 'idle',
    recordingLimit: MAX_RECORDED_EVENTS
  });
});

app.get('/api/llm/config', (_req, res) => {
  const c = getLLMConfig();
  res.json({ ...c, apiKeyConfigured: !!c.apiKey, apiKey: c.apiKey ? '•••••••• (saved)' : '' });
});

app.post('/api/llm/config', (req, res) => {
  try {
    const c = setLLMConfig(req.body || {});
    res.json({
      ok: true,
      provider: c.provider,
      model: c.model,
      baseUrl: c.baseUrl,
      apiKeyConfigured: !!c.apiKey,
      timeoutMs: c.timeoutMs,
      maxTokens: c.maxTokens
    });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

app.get('/api/reports', (_req, res) => {
  try {
    const registry = JSON.parse(fs.readFileSync(registryFile, 'utf8'));
    res.json({ tasks: registry.slice(-25).reverse() });
  } catch {
    res.json({ tasks: [] });
  }
});

app.get('/api/history', (_req, res) => {
  try {
    const store = ensureStore();
    const websites = Object.values(store.websites || {});
    const executions = (store.executions || []).slice(-50).reverse();
    res.json({ websites, executions });
  } catch {
    res.json({ websites: [], executions: [] });
  }
});

app.post('/api/record/start', async (req, res) => {
  try {
    const result = await startRecording(req.body?.url);
    res.json(result);
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

app.post('/api/record/stop', async (_req, res) => {
  try {
    if (!session || session.phase !== 'recording') return res.status(409).json({ error: 'No active user recording.' });
    const id = session.id;
    finishSession().catch(err => {
      if (session?.id === id) {
        session.phase = 'failed';
        session.processingError = err.stack || err.message;
      }
    });
    res.json({ id, phase: 'processing', message: 'Demo captured. Generating the test case and automatically replaying it now.' });
  } catch (e) {
    res.status(500).json({ error: e.message });
  }
});

app.post('/api/autotest/start', async (req, res) => {
  try {
    if (session && !['complete', 'failed'].includes(session.phase)) {
      return res.status(409).json({ error: 'Another recording, replay, or autotest session is already active.' });
    }
    const url = req.body?.url;
    const maxTabs = Number(req.body?.maxTabs || 10);
    let parsed;
    try { parsed = new URL(url); } catch { throw new Error('Enter a valid URL including https://'); }
    if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Only HTTP and HTTPS websites are allowed.');

    runAutotest(url, {
      maxTabs,
      headless: HEADLESS_REPLAY,
      reportsDir,
      profilesDir,
      onSessionInit: s => {
        session = s;
      }
    })
      .then(s => {
        s.taskId = saveTaskRegistry({
          mode: 'autotest',
          runId: s.id,
          startUrl: s.startUrl,
          title: `Autotest: ${parsed.hostname}`,
          goal: `Automated tab-by-tab flow, media, form & API parity scan (${s.tabs?.length || 0} tabs)`,
          finishedAt: s.finishedAt,
          status: s.status
        });
        fs.writeFileSync(
          path.join(s.dir, 'session.json'),
          JSON.stringify(
            {
              id: s.id,
              mode: 'autotest',
              websiteId: s.websiteId,
              taskId: s.taskId,
              startUrl: s.startUrl,
              finalUrl: s.finalUrl,
              startedAt: s.startedAt,
              finishedAt: s.finishedAt,
              status: s.status,
              classification: s.classification,
              sitemap: s.sitemap,
              tabs: s.tabs,
              testCases: s.testCases,
              issues: s.issues,
              comparison: s.comparison,
              automationScript: s.automationScript,
              passNumber: s.passNumber || 1,
              networkEvents: s.networkEvents,
              consoleErrors: s.consoleErrors,
              pageErrors: s.pageErrors,
              autotestVideoPath: s.autotestVideoPath,
              analysis: s.analysis,
              analysisError: s.analysisError,
              processingError: s.processingError
            },
            null,
            2
          )
        );
        fs.writeFileSync(path.join(s.dir, 'report.html'), makeAutotestReport(s), 'utf8');
      })
      .catch(err => {
        if (session) {
          session.phase = 'failed';
          session.processingError = err.stack || err.message;
        }
      });

    res.json({ phase: 'autotesting', message: 'Autotest Mode started. Scanning tabs, media, forms, and API data parity…' });
  } catch (e) {
    res.status(400).json({ error: e.message });
  }
});

app.post('/api/reports/:id/retest', async (req, res) => {
  try {
    if (session && !['complete', 'failed'].includes(session.phase)) {
      return res.status(409).json({ error: 'Another recording, replay, or autotest session is already active.' });
    }
    const id = String(req.params.id || '').replace(/[^a-zA-Z0-9_-]/g, '');
    const dir = path.join(reportsDir, id);
    const sessionFile = path.join(dir, 'session.json');
    if (!fs.existsSync(sessionFile)) return res.status(404).json({ error: 'Saved report session was not found.' });
    const saved = JSON.parse(fs.readFileSync(sessionFile, 'utf8'));
    if (!saved.automationScript) {
      const scriptFile = path.join(dir, 'automation-script.json');
      if (fs.existsSync(scriptFile)) saved.automationScript = JSON.parse(fs.readFileSync(scriptFile, 'utf8'));
    }
    if (!saved.automationScript?.steps?.length) {
      return res.status(400).json({ error: 'This report has no saved JSON automation script to replay.' });
    }

    const s = await runRetestFromScript(saved, {
      headless: HEADLESS_REPLAY,
      reportsDir,
      profilesDir,
      onSessionInit: active => { session = active; }
    });

    s.taskId = saveTaskRegistry({
      mode: 'autotest',
      runId: s.id,
      startUrl: s.startUrl,
      title: `Retest Pass #${s.passNumber}: ${safeName(s.startUrl)}`,
      goal: `Multi-pass replay of ${saved.id}`,
      finishedAt: s.finishedAt,
      status: s.status
    });

    fs.writeFileSync(
      path.join(s.dir, 'session.json'),
      JSON.stringify(
        {
          id: s.id,
          mode: 'autotest',
          isRetest: true,
          passNumber: s.passNumber,
          parentRunId: s.parentRunId,
          websiteId: s.websiteId,
          taskId: s.taskId,
          startUrl: s.startUrl,
          finalUrl: s.finalUrl,
          startedAt: s.startedAt,
          finishedAt: s.finishedAt,
          status: s.status,
          classification: s.classification,
          sitemap: s.sitemap,
          tabs: s.tabs,
          testCases: s.testCases,
          issues: s.issues,
          comparison: s.comparison,
          automationScript: s.automationScript,
          networkEvents: s.networkEvents,
          consoleErrors: s.consoleErrors,
          pageErrors: s.pageErrors,
          autotestVideoPath: s.autotestVideoPath,
          analysis: s.analysis,
          analysisError: s.analysisError,
          processingError: s.processingError
        },
        null,
        2
      )
    );
    fs.writeFileSync(path.join(s.dir, 'report.html'), makeAutotestReport(s), 'utf8');
    res.json({ ok: true, runId: s.id, passNumber: s.passNumber, status: s.status, reportUrl: `/reports/${encodeURIComponent(s.id)}/report.html` });
  } catch (e) {
    if (session) session.phase = 'failed';
    res.status(500).json({ error: e.message });
  }
});

app.get('/api/session/status', (_req, res) => {
  if (!session) return res.json({ phase: 'idle' });
  res.json({
    id: session.id,
    mode: session.mode || 'record',
    phase: session.phase,
    status: session.status,
    classification: session.classification || null,
    liveProgress: session.liveProgress || null,
    eventCount: session.events?.filter(e => e.actor === 'user').length || 0,
    replayCount: session.replayInteractions?.length || 0,
    tabCount: session.tabs?.length || 0,
    reportUrl: session.phase === 'complete' ? `/reports/${encodeURIComponent(session.id)}/report.html` : null,
    error: session.processingError ? String(session.processingError).split('\n')[0] : null
  });
});

app.post('/api/reports/:id/replay', async (req, res) => {
  try {
    if (session && !['complete', 'failed'].includes(session.phase)) {
      return res.status(409).json({ error: 'Another recording, replay, or autotest session is already active.' });
    }
    const id = String(req.params.id || '').replace(/[^a-zA-Z0-9_-]/g, '');
    const dir = path.join(reportsDir, id);
    const sessionFile = path.join(dir, 'session.json');
    if (!fs.existsSync(sessionFile)) return res.status(404).json({ error: 'Saved report session was not found.' });
    const saved = JSON.parse(fs.readFileSync(sessionFile, 'utf8'));
    if (!saved.testCase) return res.status(400).json({ error: 'This report has no generated test case to replay.' });

    const previousState = saved.finalState || null;
    const previousReplay = saved.replayInteractions || [];
    const previousStatus = saved.replayStatus || saved.status || 'unknown';
    const s = (session = {
      ...saved,
      id,
      dir,
      profileDir: path.join(profilesDir, id),
      phase: 'replaying',
      status: 'Replaying saved task',
      events: saved.events || [],
      networkEvents: saved.networkEvents || [],
      replayInteractions: [],
      observations: [],
      testCase: saved.testCase,
      analysis: null,
      startedAt: stamp(),
      finishedAt: null
    });

    await replayTest(s);
    s.comparisonDiffs = compareStates(previousState, s.finalState);
    const oldFailed = previousReplay.filter(x => x.outcome === 'failed').length;
    const newFailed = s.replayInteractions.filter(x => x.outcome === 'failed').length;
    if (previousStatus !== s.replayStatus) {
      s.comparisonDiffs.unshift({ kind: 'Replay status changed', text: `${previousStatus} → ${s.replayStatus}` });
    }
    if (oldFailed !== newFailed) {
      s.comparisonDiffs.push({ kind: 'Failed actions changed', text: `${oldFailed} → ${newFailed}` });
    }
    s.comparisonSummary = previousState
      ? 'Compared the last saved replay state with this replay. Only changed URL, title and visible page-text lines are listed below.'
      : 'No earlier replay baseline existed; this run becomes the baseline.';
    s.finishedAt = stamp();
    s.status = s.replayStatus || 'Finished';
    s.phase = 'complete';

    fs.writeFileSync(
      sessionFile,
      JSON.stringify(
        {
          ...saved,
          finishedAt: s.finishedAt,
          status: s.status,
          replayInteractions: s.replayInteractions,
          observations: s.observations,
          finalUrl: s.finalUrl,
          finalState: s.finalState,
          replaySummary: s.replaySummary,
          replayStatus: s.replayStatus,
          replayVideoPath: s.replayVideoPath,
          comparisonDiffs: s.comparisonDiffs,
          comparisonSummary: s.comparisonSummary
        },
        null,
        2
      )
    );
    fs.writeFileSync(path.join(dir, 'report.html'), makeReport(s), 'utf8');
    res.json({ ok: true, status: s.status, diffCount: s.comparisonDiffs.length });
  } catch (err) {
    if (session) session.phase = 'failed';
    res.status(500).json({ error: err.message });
  }
});

app.get('/reports', (_req, res) => res.redirect('/'));
app.use('/reports', express.static(reportsDir));
app.listen(PORT, () => console.log(`LLM demo recorder, replay & autotest ready at http://localhost:${PORT}`));
