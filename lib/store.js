const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const dataDir = path.join(__dirname, '..', 'data');
const storePath = path.join(dataDir, 'store.json');

function ensureStore() {
  fs.mkdirSync(dataDir, { recursive: true });
  if (!fs.existsSync(storePath)) {
    const initial = { websites: {}, executions: [], testCases: {}, issues: {} };
    fs.writeFileSync(storePath, JSON.stringify(initial, null, 2));
    return initial;
  }
  try {
    const parsed = JSON.parse(fs.readFileSync(storePath, 'utf8'));
    return {
      websites: parsed.websites || {},
      executions: parsed.executions || [],
      testCases: parsed.testCases || {},
      issues: parsed.issues || {}
    };
  } catch {
    return { websites: {}, executions: [], testCases: {}, issues: {} };
  }
}

function saveStore(store) {
  fs.mkdirSync(dataDir, { recursive: true });
  fs.writeFileSync(storePath, JSON.stringify(store, null, 2));
}

function normalizeWebsiteId(url) {
  try {
    const u = new URL(url);
    const host = u.hostname.toLowerCase().replace(/^www\./, '');
    const port = u.port ? `:${u.port}` : '';
    return `${u.protocol}//${host}${port}`;
  } catch {
    return String(url || '').toLowerCase().trim();
  }
}

function stableHash(input) {
  return crypto.createHash('sha1').update(String(input)).digest('hex').slice(0, 12);
}

function upsertWebsite(store, { url, title, classification, sitemapPages }) {
  const websiteId = normalizeWebsiteId(url);
  const existing = store.websites[websiteId] || {
    websiteId,
    url,
    name: title || websiteId,
    category: classification?.category || 'Other',
    classification: classification || null,
    discoveredPages: [],
    createdAt: new Date().toISOString(),
    runIds: []
  };

  if (title) existing.name = title;
  if (classification) {
    existing.category = classification.category || existing.category;
    existing.classification = classification;
  }
  if (Array.isArray(sitemapPages) && sitemapPages.length) {
    const pageMap = new Map((existing.discoveredPages || []).map(p => [p.url, p]));
    for (const p of sitemapPages) {
      pageMap.set(p.url, { ...(pageMap.get(p.url) || {}), ...p });
    }
    existing.discoveredPages = [...pageMap.values()];
  }
  existing.updatedAt = new Date().toISOString();
  store.websites[websiteId] = existing;
  return existing;
}

/**
 * Deduplicates and versions test cases using stable identifiers:
 * websiteId + pagePath + feature + element + actionType.
 */
function upsertTestCases(store, websiteId, runId, rawCases) {
  const results = [];
  const siteCases = Object.values(store.testCases).filter(c => c.websiteId === websiteId);
  let nextNum = siteCases.length + 1;

  for (const tc of rawCases) {
    const pageKey = (() => {
      try { return new URL(tc.pageUrl || websiteId).pathname; } catch { return '/'; }
    })();
    const sig = stableHash(`${websiteId}|${pageKey}|${tc.feature || ''}|${tc.element || ''}|${tc.actionType || ''}`);
    const existing = Object.values(store.testCases).find(c => c.websiteId === websiteId && c.signature === sig);

    if (existing) {
      const stepsChanged = JSON.stringify(existing.steps) !== JSON.stringify(tc.steps);
      if (stepsChanged) existing.version = (existing.version || 1) + 1;
      existing.name = tc.name || existing.name;
      existing.steps = tc.steps || existing.steps;
      existing.testData = tc.testData ?? existing.testData;
      existing.expectedResult = tc.expectedResult || existing.expectedResult;
      existing.actualResult = tc.actualResult;
      existing.status = tc.status;
      existing.retryCount = tc.retryCount || 0;
      existing.apiInfo = tc.apiInfo || null;
      existing.failureExplanation = tc.failureExplanation || null;
      existing.evidence = tc.evidence || null;
      existing.crossCheck = tc.crossCheck || null;
      existing.keywords = tc.keywords || existing.keywords || [];
      existing.beforeObservation = tc.beforeObservation || existing.beforeObservation || null;
      existing.lastRunId = runId;
      existing.updatedAt = new Date().toISOString();
      results.push({ ...existing, deduplicated: true });
    } else {
      const id = `TC-${String(nextNum++).padStart(3, '0')}`;
      const key = `${websiteId}::${id}`;
      const created = {
        id,
        key,
        signature: sig,
        websiteId,
        version: 1,
        name: tc.name,
        page: tc.page || pageKey,
        pageUrl: tc.pageUrl || websiteId,
        feature: tc.feature || 'General',
        element: tc.element || '',
        actionType: tc.actionType || 'interact',
        preconditions: tc.preconditions || [],
        testData: tc.testData ?? null,
        steps: tc.steps || [],
        expectedResult: tc.expectedResult || '',
        actualResult: tc.actualResult || '',
        status: tc.status || 'SKIPPED',
        retryCount: tc.retryCount || 0,
        apiInfo: tc.apiInfo || null,
        failureExplanation: tc.failureExplanation || null,
        evidence: tc.evidence || null,
        crossCheck: tc.crossCheck || null,
        keywords: tc.keywords || [],
        beforeObservation: tc.beforeObservation || null,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        lastRunId: runId
      };
      store.testCases[key] = created;
      results.push({ ...created, deduplicated: false });
    }
  }
  return results;
}

function recordExecution(store, execSummary) {
  const existingIdx = store.executions.findIndex(e => e.runId === execSummary.runId);
  if (existingIdx >= 0) store.executions[existingIdx] = execSummary;
  else store.executions.push(execSummary);

  const site = store.websites[execSummary.websiteId];
  if (site && !site.runIds.includes(execSummary.runId)) {
    site.runIds.push(execSummary.runId);
  }
}

/**
 * Returns the last human-recorded run for a website (mode === 'record').
 */
function getLatestHumanRun(store, websiteId, currentRunId) {
  const runs = store.executions
    .filter(e => e.websiteId === websiteId && e.runId !== currentRunId && e.mode === 'record')
    .sort((a, b) => new Date(a.finishedAt || a.startedAt) - new Date(b.finishedAt || b.startedAt));
  return runs.length ? runs[runs.length - 1] : null;
}

function getPreviousExecution(store, websiteId, currentRunId) {
  const runs = store.executions
    .filter(e => e.websiteId === websiteId && e.runId !== currentRunId && e.status !== 'running')
    .sort((a, b) => new Date(a.finishedAt || a.startedAt) - new Date(b.finishedAt || b.startedAt));
  return runs.length ? runs[runs.length - 1] : null;
}

module.exports = {
  ensureStore,
  saveStore,
  normalizeWebsiteId,
  stableHash,
  upsertWebsite,
  upsertTestCases,
  recordExecution,
  getPreviousExecution,
  getLatestHumanRun
};
