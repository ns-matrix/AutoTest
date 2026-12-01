const { askLLM, extractJson } = require('./llm');
const { stableHash } = require('./store');

/**
 * IssueTrackingEngine:
 * Maintains persistent ISSUE-001 IDs per website and tracks lifecycle:
 * new -> open (existing) -> resolved -> reappeared.
 */
function trackIssues(store, websiteId, runId, detectedIssues) {
  const siteIssues = Object.values(store.issues).filter(i => i.websiteId === websiteId);
  let nextNum = siteIssues.length + 1;
  const now = new Date().toISOString();
  const seenKeys = new Set();
  const tracked = [];

  const seenRunSigs = new Set();
  for (const iss of detectedIssues) {
    const sig = stableHash(`${websiteId}|${iss.category}|${iss.category === 'api' ? 'sitewide' : (iss.affectedPagePath || '/')}|${iss.signatureKey || iss.title}`);
    if (seenRunSigs.has(sig)) continue;
    seenRunSigs.add(sig);
    const existing = Object.values(store.issues).find(i => i.websiteId === websiteId && i.signature === sig);

    if (existing) {
      seenKeys.add(existing.key);
      const wasResolved = existing.status === 'resolved';
      existing.status = wasResolved ? 'reappeared' : 'existing';
      existing.lifecycleState = wasResolved ? 'REAPPEARED' : 'EXISTING_UNRESOLVED';
      existing.lastSeenRunId = runId;
      existing.lastSeenAt = now;
      existing.occurrences = (existing.occurrences || 1) + 1;
      existing.description = iss.description || existing.description;
      existing.evidence = iss.evidence || existing.evidence;
      existing.screenshot = iss.screenshot || existing.screenshot;
      existing.networkEvidence = iss.networkEvidence || existing.networkEvidence;
      tracked.push({ ...existing });
    } else {
      const id = `ISSUE-${String(nextNum++).padStart(3, '0')}`;
      const key = `${websiteId}::${id}`;
      seenKeys.add(key);
      const created = {
        id,
        key,
        signature: sig,
        websiteId,
        category: iss.category || 'functional',
        title: iss.title,
        description: iss.description,
        severity: iss.severity || 'medium',
        priority: iss.priority || 'P2',
        affectedPage: iss.affectedPage || '',
        affectedPagePath: iss.affectedPagePath || '/',
        reproductionSteps: iss.reproductionSteps || [],
        expectedBehavior: iss.expectedBehavior || '',
        actualBehavior: iss.actualBehavior || '',
        screenshot: iss.screenshot || null,
        networkEvidence: iss.networkEvidence || null,
        evidence: iss.evidence || null,
        suggestedResolution: iss.suggestedResolution || '',
        status: 'new',
        lifecycleState: 'NEW',
        firstSeenRunId: runId,
        lastSeenRunId: runId,
        firstSeenAt: now,
        lastSeenAt: now,
        occurrences: 1
      };
      store.issues[key] = created;
      tracked.push({ ...created });
    }
  }

  // Mark previously open/existing/reappeared issues not seen in this run as resolved
  const resolved = [];
  for (const iss of siteIssues) {
    if (!seenKeys.has(iss.key) && iss.status !== 'resolved') {
      iss.status = 'resolved';
      iss.lifecycleState = 'RESOLVED';
      iss.resolvedInRunId = runId;
      iss.resolvedAt = now;
      resolved.push({ ...iss });
    }
  }

  return { activeIssues: tracked, resolvedIssues: resolved };
}

/**
 * Extracts verified, evidence-backed defects from page scans, API parity, network failures, and test cases.
 */
function extractVerifiedIssues(pages, testCases) {
  const issues = [];

  for (const p of pages) {
    const pagePath = (() => { try { return new URL(p.url).pathname; } catch { return '/'; } })();
    const brokenImgs = (p.scrollInfo?.inventory?.images || []).filter(i => i.broken);
    if (brokenImgs.length > 0) {
      issues.push({
        category: 'media',
        signatureKey: `broken-images-${brokenImgs.map(b => b.src).slice(0, 3).join(',')}`,
        title: `Broken image(s) detected on ${p.label || pagePath}`,
        description: `${brokenImgs.length} image(s) failed to load (naturalWidth=0). Sample: ${brokenImgs.slice(0, 3).map(b => b.src).join(', ')}`,
        severity: 'medium',
        priority: 'P2',
        affectedPage: p.url,
        affectedPagePath: pagePath,
        reproductionSteps: [`Navigate to ${p.url}`, 'Scroll through the page and inspect rendered <img> elements'],
        expectedBehavior: 'All visible images should load with naturalWidth > 0 and HTTP 200.',
        actualBehavior: `${brokenImgs.length} image(s) rendered broken.`,
        screenshot: p.scrollInfo?.screenshots?.[0]?.file || null,
        suggestedResolution: 'Verify image URLs, CDN paths, and asset availability.'
      });
    }

    const brokenMed = (p.scrollInfo?.inventory?.media || []).filter(m => m.broken);
    if (brokenMed.length > 0) {
      issues.push({
        category: 'media',
        signatureKey: `broken-media-${brokenMed[0].tag}`,
        title: `Broken media element(s) on ${p.label || pagePath}`,
        description: `${brokenMed.length} media element(s) reported errors: ${brokenMed.slice(0, 3).map(m => `${m.tag} (${m.status})`).join(', ')}`,
        severity: 'medium',
        priority: 'P2',
        affectedPage: p.url,
        affectedPagePath: pagePath,
        reproductionSteps: [`Navigate to ${p.url}`, 'Inspect video/audio/iframe elements'],
        expectedBehavior: 'Media elements should have valid sources and no MediaError.',
        actualBehavior: brokenMed.map(m => `${m.tag}: ${m.status}`).join('; '),
        suggestedResolution: 'Check media source URLs and codec/MIME support.'
      });
    }

    for (const req of (p.failedRequests || [])) {
      issues.push({
        category: 'api',
        signatureKey: `http-${req.status}-${req.target}`,
        title: `Failed network/API request: ${req.target} (${req.status})`,
        description: `Request ${req.target} failed with status ${req.status}${req.error ? `: ${req.error}` : ''}.`,
        severity: req.status >= 500 ? 'high' : 'medium',
        priority: req.status >= 500 ? 'P1' : 'P2',
        affectedPage: p.url,
        affectedPagePath: pagePath,
        reproductionSteps: [`Navigate to ${p.url}`, `Observe network request ${req.target}`],
        expectedBehavior: 'API/network request should succeed with HTTP 2xx/3xx.',
        actualBehavior: `Returned ${req.status}${req.error ? ` (${req.error})` : ''}.`,
        networkEvidence: req,
        suggestedResolution: 'Inspect backend endpoint handler, parameters, and server logs.'
      });
    }

    for (const parity of (p.apiParity || [])) {
      if (parity.parityStatus === 'NONE_VISIBLE' || parity.parityStatus === 'PARTIAL_OR_BROKEN') {
        issues.push({
          category: 'api-ui-parity',
          signatureKey: `parity-${parity.apiUrl}`,
          title: `API-to-Frontend data mismatch on ${parity.apiUrl}`,
          description: `API returned ${parity.apiItemCount} item(s) at '${parity.arrayPath}', but ${parity.visibleInFrontendCount}/${parity.checkedItemCount} text items and ${parity.imageMatchedCount} images were visible in UI (${parity.brokenImageCount} broken images).`,
          severity: parity.parityStatus === 'NONE_VISIBLE' ? 'high' : 'medium',
          priority: parity.parityStatus === 'NONE_VISIBLE' ? 'P1' : 'P2',
          affectedPage: p.url,
          affectedPagePath: pagePath,
          reproductionSteps: [`Open ${p.url}`, `Trigger/inspect ${parity.apiUrl}`, 'Compare JSON items against rendered UI'],
          expectedBehavior: 'All active items and images returned by the API should render visibly in the frontend.',
          actualBehavior: `Parity status: ${parity.parityStatus} (${parity.missingCount} missing text items, ${parity.brokenImageCount} broken images).`,
          networkEvidence: { apiUrl: parity.apiUrl, httpStatus: parity.httpStatus, apiItemCount: parity.apiItemCount },
          suggestedResolution: 'Verify frontend data binding, pagination/virtualization, and image URL rendering.'
        });
      }
    }

    if ((p.consoleErrors || []).length > 0 || (p.pageErrors || []).length > 0) {
      const sample = (p.pageErrors?.[0]?.message || p.consoleErrors?.[0]?.message || '').slice(0, 140);
      issues.push({
        category: 'runtime-error',
        signatureKey: `console-err-${sample.slice(0, 60)}`,
        title: `JavaScript / Console errors on ${p.label || pagePath}`,
        description: `${p.consoleErrors.length} console error(s) and ${p.pageErrors.length} uncaught page error(s). Sample: ${sample}`,
        severity: p.pageErrors.length > 0 ? 'high' : 'medium',
        priority: p.pageErrors.length > 0 ? 'P1' : 'P2',
        affectedPage: p.url,
        affectedPagePath: pagePath,
        reproductionSteps: [`Open ${p.url}`, 'Open browser DevTools console'],
        expectedBehavior: 'Zero uncaught JavaScript or console errors.',
        actualBehavior: sample,
        suggestedResolution: 'Fix the JavaScript exception or failed resource reference.'
      });
    }
  }

  for (const tc of testCases) {
    if (tc.status === 'FAILED') {
      issues.push({
        category: 'functional-test',
        signatureKey: `tc-fail-${tc.signature || tc.name}`,
        title: `Test case failed: ${tc.name} (${tc.id})`,
        description: tc.failureExplanation || tc.actualResult || 'Automated functional test failed after retry.',
        severity: 'high',
        priority: 'P1',
        affectedPage: tc.pageUrl || '',
        affectedPagePath: tc.page || '/',
        reproductionSteps: tc.steps || [],
        expectedBehavior: tc.expectedResult || '',
        actualBehavior: tc.actualResult || '',
        screenshot: tc.evidence?.afterScreenshot || null,
        networkEvidence: tc.apiInfo || null,
        suggestedResolution: 'Review test step evidence and application handler for this feature.'
      });
    }
  }

  return issues;
}

/**
 * HistoricalComparisonEngine & RegressionDetectionEngine:
 * Compares the current execution against the previous execution for the same website.
 */
function compareWithHistory(previousExec, currentExec, trackedIssuesResult) {
  if (!previousExec) {
    return {
      hasBaseline: false,
      summary: 'First execution for this website. Saved as the historical baseline.',
      metricsComparison: [],
      regressions: [],
      improvements: [],
      newPages: currentExec.pageUrls || [],
      removedPages: []
    };
  }

  const prevPassRate = previousExec.totalTestCases
    ? Math.round((previousExec.passed / previousExec.totalTestCases) * 100)
    : 0;
  const currPassRate = currentExec.totalTestCases
    ? Math.round((currentExec.passed / currentExec.totalTestCases) * 100)
    : 0;

  const prevPages = new Set(previousExec.pageUrls || []);
  const currPages = new Set(currentExec.pageUrls || []);
  const newPages = [...currPages].filter(u => !prevPages.has(u));
  const removedPages = [...prevPages].filter(u => !currPages.has(u));

  const prevTcMap = new Map((previousExec.testCaseSnapshots || []).map(t => [t.signature, t]));
  const newFailures = [];
  const fixedFailures = [];
  const unchangedFailures = [];

  for (const tc of (currentExec.testCaseSnapshots || [])) {
    const prev = prevTcMap.get(tc.signature);
    if (!prev) {
      if (tc.status === 'FAILED') newFailures.push(tc.name);
      continue;
    }
    if (prev.status === 'PASSED' && tc.status === 'FAILED') newFailures.push(`${tc.id}: ${tc.name} (previously PASSED)`);
    else if (prev.status === 'FAILED' && tc.status === 'PASSED') fixedFailures.push(`${tc.id}: ${tc.name}`);
    else if (prev.status === 'FAILED' && tc.status === 'FAILED') unchangedFailures.push(`${tc.id}: ${tc.name}`);
  }

  const newIssues = trackedIssuesResult.activeIssues.filter(i => i.lifecycleState === 'NEW');
  const reappearedIssues = trackedIssuesResult.activeIssues.filter(i => i.lifecycleState === 'REAPPEARED');
  const existingIssues = trackedIssuesResult.activeIssues.filter(i => i.lifecycleState === 'EXISTING_UNRESOLVED');
  const resolvedIssues = trackedIssuesResult.resolvedIssues || [];

  const perfRegressions = [];
  if (previousExec.avgTtfbMs && currentExec.avgTtfbMs && currentExec.avgTtfbMs > previousExec.avgTtfbMs * 1.5 && currentExec.avgTtfbMs - previousExec.avgTtfbMs > 150) {
    perfRegressions.push(`Average TTFB increased from ${previousExec.avgTtfbMs}ms to ${currentExec.avgTtfbMs}ms`);
  }

  return {
    hasBaseline: true,
    previousRunId: previousExec.runId,
    previousDate: previousExec.finishedAt,
    summary: `Compared against previous run (${previousExec.runId}). Pass rate: ${prevPassRate}% → ${currPassRate}% (${currPassRate - prevPassRate >= 0 ? '+' : ''}${currPassRate - prevPassRate}%). New issues: ${newIssues.length}, Reappeared: ${reappearedIssues.length}, Resolved: ${resolvedIssues.length}.`,
    passRateDelta: currPassRate - prevPassRate,
    metricsComparison: [
      { metric: 'Pages tested', previous: previousExec.pagesTested, current: currentExec.pagesTested },
      { metric: 'Test cases', previous: previousExec.totalTestCases, current: currentExec.totalTestCases },
      { metric: 'Passed', previous: previousExec.passed, current: currentExec.passed },
      { metric: 'Failed', previous: previousExec.failed, current: currentExec.failed },
      { metric: 'Pass rate', previous: `${prevPassRate}%`, current: `${currPassRate}%` },
      { metric: 'New issues', previous: previousExec.newIssuesCount ?? 0, current: newIssues.length },
      { metric: 'Resolved issues', previous: previousExec.resolvedIssuesCount ?? 0, current: resolvedIssues.length }
    ],
    newFailures,
    fixedFailures,
    unchangedFailures,
    newIssuesCount: newIssues.length,
    reappearedIssuesCount: reappearedIssues.length,
    existingIssuesCount: existingIssues.length,
    resolvedIssuesCount: resolvedIssues.length,
    newPages,
    removedPages,
    perfRegressions
  };
}

/**
 * LLMObservationEngine:
 * Generates deduplicated, meaningful observations from evidence (never for no-op clicks).
 */
async function generateMeaningfulObservations({ url, classification, pages, testCases, issues, comparison }) {
  const compactPages = pages.map(p => ({
    step: p.step,
    label: p.label,
    url: p.url,
    title: p.title || '',
    sections: (p.sections || []).map(sec => ({
      name: sec.name,
      purpose: sec.purpose,
      interactiveElements: sec.interactiveElements,
      mediaElements: sec.mediaElements,
      headings: sec.headings || []
    })),
    // Full element inventory — given to LLM so it can recognise specific UI controls
    elements: {
      buttons: (p.scrollInfo?.inventory?.buttons || []).slice(0, 30).map(b => ({ text: b.text, role: b.role, disabled: b.disabled })),
      links: (p.scrollInfo?.inventory?.links || []).slice(0, 25).map(l => ({ text: l.text, href: l.href, suspicious: l.suspicious })),
      inputs: (p.scrollInfo?.inventory?.optionsAndInputs || []).slice(0, 20).map(o => ({ tag: o.tag, type: o.type, label: o.label })),
      images: {
        total: (p.scrollInfo?.inventory?.images || []).length,
        broken: (p.scrollInfo?.inventory?.images || []).filter(i => i.broken).length,
        samples: (p.scrollInfo?.inventory?.images || []).slice(0, 10).map(i => ({ src: i.src, broken: i.broken, natural: i.naturalSize }))
      },
      media: (p.scrollInfo?.inventory?.media || []).slice(0, 10).map(m => ({ tag: m.tag, src: m.src, status: m.status, broken: m.broken }))
    },
    // Interactive elements discovered via full DOM walk
    interactiveElementCounts: p.elements?.counts || {},
    // BOM / DOM / WPT
    performance: {
      ttfbMs: p.bomDomWpt?.wpt?.navigation?.ttfbMs,
      fcpMs: p.bomDomWpt?.wpt?.paint?.firstContentfulPaintMs,
      lcpMs: p.bomDomWpt?.wpt?.paint?.lcpMs,
      domNodes: p.bomDomWpt?.dom?.totalNodes,
      missingH1: p.bomDomWpt?.dom?.missingH1,
      horizontalOverflow: p.bomDomWpt?.dom?.horizontalOverflow,
      ariaElements: p.bomDomWpt?.dom?.ariaElements,
      resources: p.bomDomWpt?.wpt?.resources?.totalCount
    },
    apiCalls: (p.apiParity || []).map(a => ({ apiUrl: a.apiUrl, status: a.httpStatus, items: a.apiItemCount, visible: a.visibleInFrontendCount, parity: a.parityStatus, brokenImages: a.brokenImageCount })),
    failedRequests: (p.failedRequests || []).slice(0, 10),
    consoleErrors: (p.consoleErrors || []).length,
    pageErrors: (p.pageErrors || []).length,
    scrollDepthPx: p.scrollInfo?.maxScrollHeight || 0,
    viewportSlices: p.scrollInfo?.totalScrollSteps || 0
  }));

  const compactTests = testCases.map(tc => ({
    id: tc.id,
    name: tc.name,
    status: tc.status,
    retryCount: tc.retryCount,
    api: tc.apiInfo?.endpoint || null,
    actual: tc.actualResult
  }));

  const prompt = `You are a senior QA Architect writing an evidence-based autonomous website testing report.

Rules:
- Only report meaningful, evidence-backed observations (API responses, navigation outcomes, broken media, form validation, test case results, regressions).
- For each page, analyse the full element inventory: buttons by name/role, broken images by src, media errors, link destinations, input fields, and API-to-frontend parity.
- Reference specific element names (e.g. button "Subscribe", broken image "/img/watch-1.png") — do not use generic descriptions.
- Never invent defects, endpoints, or results not present in the evidence.
- Distinguish clearly between verified defects and recommendations.

Return JSON only:
{"passFail":"PASS|PARTIAL|FAIL","summary":"concise executive summary mentioning discovered pages and key element findings","observations":["specific evidence-backed observation — reference element names, API endpoints, HTTP status codes, counts"],"recommendations":["practical improvement grounded in a specific finding"],"finalAssessment":"overall quality, accessibility, performance, unresolved issues"}

WEBSITE: ${url}
CLASSIFICATION: ${JSON.stringify(classification)}
PAGES (${pages.length}): ${JSON.stringify(compactPages).slice(0, 14000)}
TEST CASES (${testCases.length}): ${JSON.stringify(compactTests).slice(0, 8000)}
ISSUES (${issues.activeIssues.length} active, ${issues.resolvedIssues.length} resolved): ${JSON.stringify(issues.activeIssues.map(i => ({ id: i.id, title: i.title, state: i.lifecycleState, severity: i.severity, description: i.description }))).slice(0, 5000)}
HISTORICAL COMPARISON: ${JSON.stringify(comparison)}`;

  try {
    return extractJson(await askLLM([
      { role: 'system', content: 'Output valid JSON only. Report only evidence-supported QA conclusions.' },
      { role: 'user', content: prompt }
    ], 0.05));
  } catch (err) {
    const shortErr = String(err.message || '').split('{')[0].trim().slice(0, 140) || 'LLM provider error';
    return {
      passFail: testCases.some(t => t.status === 'FAILED') || issues.activeIssues.some(i => i.severity === 'high') ? 'FAIL' : issues.activeIssues.length > 0 ? 'PARTIAL' : 'PASS',
      summary: `Autonomous scan completed ${pages.length} page(s) and ${testCases.length} test case(s). LLM synthesis unavailable (${shortErr}).`,
      observations: issues.activeIssues.map(i => `${i.id} [${i.lifecycleState}]: ${i.title}`),
      recommendations: ['Review flagged issues and failed test cases in the detailed sections below.'],
      finalAssessment: 'Deterministic evidence collected; LLM narrative skipped due to transient provider error.'
    };
  }
}

module.exports = {
  trackIssues,
  extractVerifiedIssues,
  compareWithHistory,
  generateMeaningfulObservations
};
