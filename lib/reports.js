const path = require('path');

const escapeHtml = v =>
  String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  }[c]));

const stamp = () => new Date().toISOString();

const highlightKeywords = v => {
  const escaped = escapeHtml(v);
  return escaped.replace(
    /\b(PASSED|FAILED|VERIFIED|MISSED|RESOLVED|REAPPEARED|NEW|PARTIAL|HTTP\s+\d{3}|ALL_VISIBLE|PARTIAL_OR_BROKEN|NONE_VISIBLE)\b|(\/api\/[^\s<,"')]+)/g,
    m => `<mark class="kw">${m}</mark>`
  );
};

const REPORT_CSS = `
*{box-sizing:border-box}
body{margin:28px auto;padding:0 18px;max-width:1280px;background:#0a1220;color:#eaf0f7;font:15px Inter,Segoe UI,Arial,sans-serif;line-height:1.5}
header,.panel,.event{background:#121e2e;border:1px solid #2a3d54;border-radius:14px;padding:22px;margin:16px 0}
h1{font-size:28px;margin:0 0 8px}
h2{margin:0 0 14px;font-size:20px}
h3{margin:16px 0 8px;font-size:16px;color:#cfe2f5}
.muted,small{color:#9db0c4}
.pill{display:inline-block;background:#203a50;padding:5px 12px;border-radius:20px;font-weight:600;font-size:13px}
.pill.ok{background:#16382b;color:#71e4a5}
.pill.warn{background:#3e2f16;color:#ffd18a}
.pill.bad{background:#3e1b22;color:#ff94a4}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.trio{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.pair img,.trio img{width:100%;height:auto;border:1px solid #344b63;border-radius:9px}
.pair small,.trio small{display:block;overflow-wrap:anywhere;margin-top:4px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:220px;overflow:auto;background:#0a1524;padding:10px;border-radius:8px;color:#bdcddd}
.eventtop{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.ok{color:#71e4a5}
.warn{color:#ffd18a}
.bad{color:#ff94a4}
li{margin:6px 0}
a{color:#80e4dc}
code{background:#0a1524;padding:2px 6px;border-radius:4px;font-size:13px}
table{width:100%;border-collapse:collapse;margin:10px 0;font-size:14px}
th,td{border:1px solid #283d54;padding:9px 10px;text-align:left;vertical-align:top}
th{background:#0d1828;color:#cfe2f5}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:14px 0}
.metric{background:#0b1727;border:1px solid #293d54;border-radius:10px;padding:12px}
.metric b{display:block;font-size:20px;margin-top:4px}
button{border:0;border-radius:8px;padding:10px 15px;font-weight:700;cursor:pointer;background:#70d6cf;color:#06181b}
button:disabled{opacity:.5;cursor:not-allowed}
mark.kw{background:#1c3d5a;color:#9de8ff;padding:1px 6px;border-radius:5px;font-weight:600}
.kw-pill{display:inline-block;background:#1a3148;color:#9de8ff;border:1px solid #2e5274;padding:2px 8px;border-radius:12px;font-size:12px;margin:2px 3px 2px 0;font-weight:600}
@media(max-width:760px){.pair{grid-template-columns:1fr}}
`;

function makeReport(s) {
  const rel = f => (f ? path.relative(s.dir, path.join(s.dir, f)).split(path.sep).join('/') : '');
  const screenshot = f =>
    f ? `<a href="${escapeHtml(rel(f))}" target="_blank"><img src="${escapeHtml(rel(f))}" loading="lazy"></a>` : '<p class="muted">Screenshot unavailable</p>';
  const userEvents = (s.events || []).filter(e => e.actor === 'user');
  const actionLabel = e =>
    ({
      click: 'Clicked',
      input: 'Entered text in',
      change: 'Changed',
      scroll: 'Scrolled on',
      submit: 'Attempted to submit',
      'form-submit-attempt': 'Submitted form on',
      'key-enter': 'Pressed Enter on',
      'key-tab': 'Pressed Tab on',
      'key-escape': 'Pressed Escape on',
      'hash-navigation': 'Changed in-page location',
      'history-navigation': 'Used browser history'
    }[e.type] || `Performed ${e.type} on`);

  const events = userEvents
    .map(
      e => `<article class="event"><div class="eventtop"><b>Step ${e.id} · User ${escapeHtml(actionLabel(e))} ${escapeHtml(e.target || 'page')}</b><span class="${e.outcome === 'success' ? 'ok' : 'warn'}">${escapeHtml(e.outcome || 'recorded')}</span></div><p><b>Time:</b> ${escapeHtml(e.time)}<br><b>Target:</b> ${escapeHtml(e.target || '—')}<br><b>Details:</b> ${escapeHtml(e.details || '—')}<br><b>User activity:</b> ${escapeHtml(`${actionLabel(e)} ${e.target || 'page'}. ${e.before?.url || ''} → ${e.after?.url || ''}`)}<br><b>LLM interpretation:</b> ${escapeHtml(e.llmAssessment?.observation || 'Included in demonstration trace')}</p><div class="pair"><div><h4>BEFORE · ${escapeHtml(e.before?.capturedAt || '')}</h4>${screenshot(e.before?.screenshot)}<small>${escapeHtml(e.before?.url || '')}</small><pre>${escapeHtml((e.before?.text || e.before?.dom?.text || '').slice(0, 1800))}</pre></div><div><h4>AFTER · ${escapeHtml(e.after?.capturedAt || '')}</h4>${screenshot(e.after?.screenshot)}<small>${escapeHtml(e.after?.url || '')}</small><pre>${escapeHtml((e.after?.text || e.after?.dom?.text || '').slice(0, 1800))}</pre></div></div></article>`
    )
    .join('');

  const observationRows = (s.observations || [])
    .map(
      (o, i) =>
        `<tr><td>${i + 1}</td><td>${escapeHtml(o.time)}</td><td>${escapeHtml(o.url)}</td><td>${escapeHtml(o.observation)}</td><td>${escapeHtml(o.goalStatus)}</td><td>${escapeHtml(o.reason)}</td></tr>`
    )
    .join('');

  const replay = (s.replayInteractions || [])
    .map(
      e => `<article class="event"><div class="eventtop"><b>Replay #${e.id} · ${escapeHtml(e.type)}</b><span class="${e.outcome === 'success' ? 'ok' : 'warn'}">${escapeHtml(e.outcome)}</span></div><p><b>Target:</b> <code>${escapeHtml(e.target || '')}</code><br><b>LLM reasoning:</b> ${escapeHtml(e.reason || '')}<br><b>Verification:</b> ${escapeHtml(e.verification || e.error || 'See paired evidence')}</p><div class="pair"><div><h4>BEFORE</h4>${screenshot(e.before?.screenshot)}<small>${escapeHtml(e.before?.url || '')}</small></div><div><h4>AFTER</h4>${screenshot(e.after?.screenshot)}<small>${escapeHtml(e.after?.url || '')}</small></div></div></article>`
    )
    .join('');

  const test = s.testCase || {};
  const list = arr => (Array.isArray(arr) ? arr : []).map(x => `<li>${escapeHtml(x)}</li>`).join('');
  const findings = s.analysis || {};

  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Recorded User Flow & LLM Replay Report</title><style>${REPORT_CSS}</style></head><body>
  <header><h1>Recorded User Flow & LLM Replay Report</h1><p><button id="rerunReplay" type="button">▶ Replay this task again</button> <span id="rerunStatus" class="muted"></span> <a href="/" style="margin-left:12px">← Back to Dashboard</a></p><p class="muted">Created ${escapeHtml(s.finishedAt || stamp())}</p><p><span class="pill">${escapeHtml(s.status || 'Complete')}</span></p><h2>${escapeHtml(test.title || 'Browser task')}</h2><p>${escapeHtml(test.goal || s.userGoal || 'User demonstration captured and analyzed.')}</p><p><b>Start URL:</b> ${escapeHtml(s.startUrl)}<br><b>User actions:</b> ${userEvents.length} · <b>Network requests (diagnostic only):</b> ${(s.networkEvents || []).length} · <b>Replay interactions:</b> ${(s.replayInteractions || []).length}</p></header>
  <section class="panel"><h2>1. LLM executive assessment · ${escapeHtml(findings.passFail || 'UNASSESSED')}</h2><p>${escapeHtml(findings.summary || s.analysisError || 'Analysis not available')}</p><p>${escapeHtml(findings.demoReplayComparison || '')}</p><h3>Verified findings</h3><ul>${list(findings.findings)}</ul><h3>Observed changes</h3><ul>${list(findings.changes)}</ul><h3>Issues</h3><ul>${list(findings.issues)}</ul><h3>Recommendations</h3><ul>${list(findings.recommendations)}</ul></section>
  <section class="panel"><h2>2. Generated test case from your demonstration</h2><p><b>Preconditions</b></p><ul>${list(test.preconditions)}</ul><p><b>Reconstructed user goal:</b> ${escapeHtml(test.goal || '')}</p><ol>${list(test.steps)}</ol><p><b>Expected results</b></p><ul>${list(test.expectedResults)}</ul></section>
  <section class="panel"><h2>3. Your recorded behaviour · paired evidence per event</h2><p class="muted">Captures include full-page website screenshots and DOM/page-state evidence. Passwords and sensitive values are redacted.</p>${events || '<p>No user interactions were captured.</p>'}<h3>Background network activity (not counted as user actions)</h3><ul>${(s.networkEvents || []).slice(0, 60).map(n => `<li>${escapeHtml(n.time)} · ${escapeHtml(n.target)} · HTTP ${escapeHtml(n.responseStatus || 'pending')} · ${escapeHtml(n.outcome || '')}${n.apiData ? ` · <b>JSON items: ${n.apiData.totalCount}</b>` : ''}</li>`).join('') || '<li>No network diagnostics captured.</li>'}</ul></section>
  <section class="panel"><h2>4. Previous run vs current replay · differences only</h2><p>${escapeHtml(s.comparisonSummary || 'The next replay will be compared with this run. The comparison highlights changed URL, title, page content and replay outcomes; unchanged content is omitted.')}</p><ul>${(s.comparisonDiffs || []).map(d => `<li><b>${escapeHtml(d.kind)}:</b> ${escapeHtml(d.text)}</li>`).join('') || '<li>No previous replay baseline is available yet.</li>'}</ul></section>
  <section class="panel"><h2>5. LLM observation timeline during replay</h2><table><thead><tr><th>#</th><th>Time</th><th>URL</th><th>Observation</th><th>Goal status</th><th>Reason</th></tr></thead><tbody>${observationRows || '<tr><td colspan="6">No replay observations recorded.</td></tr>'}</tbody></table></section>
  <section class="panel"><h2>6. Automatic LLM replay · paired evidence per action</h2><p class="muted">The agent attempts the demonstrated goal in a fresh browser session using the saved demonstration profile. This is semantic replay, not blind coordinate playback.</p>${replay || '<p>Replay did not run or no actions were needed.</p>'}</section>
  <section class="panel"><h2>7. Full-session video recordings</h2><ul>${s.demoVideoPath ? `<li><a href="${escapeHtml(path.relative(s.dir, s.demoVideoPath).split(path.sep).join('/'))}" target="_blank">Watch user demonstration recording</a></li>` : ''}${s.replayVideoPath ? `<li><a href="${escapeHtml(path.relative(s.dir, s.replayVideoPath).split(path.sep).join('/'))}" target="_blank">Watch automatic LLM replay recording</a></li>` : ''}</ul></section>
  <section class="panel"><h2>8. Replay verification</h2><p>${escapeHtml(s.replaySummary || 'Replay summary unavailable')}</p><p><b>Final page:</b> ${escapeHtml(s.finalUrl || '')}</p>${s.replayError ? `<p class="warn"><b>Replay error:</b> ${escapeHtml(s.replayError)}</p>` : ''}${s.analysisError ? `<p class="warn"><b>Report analysis error:</b> ${escapeHtml(s.analysisError)}</p>` : ''}${s.processingError ? `<p class="warn"><b>Pipeline diagnostic:</b> ${escapeHtml(String(s.processingError).slice(0, 1400))}</p>` : ''}</section>
  <script>document.getElementById('rerunReplay')?.addEventListener('click',async()=>{const b=document.getElementById('rerunReplay'),st=document.getElementById('rerunStatus');b.disabled=true;st.textContent='Starting replay…';try{const r=await fetch('/api/reports/${encodeURIComponent(s.id)}/replay',{method:'POST'});const d=await r.json();if(!r.ok)throw new Error(d.error||'Replay failed');st.textContent='Replay completed. Refreshing report…';location.reload();}catch(e){st.textContent=e.message;b.disabled=false;}});</script></body></html>`;
}

function makeAutotestReport(s) {
  const rel = f => (f ? path.relative(s.dir, path.join(s.dir, f)).split(path.sep).join('/') : '');
  const list = arr => (Array.isArray(arr) ? arr : []).map(x => `<li>${escapeHtml(x)}</li>`).join('');
  const tabs = s.tabs || [];
  const testCases = s.testCases || [];
  const activeIssues = s.issues?.activeIssues || [];
  const resolvedIssues = s.issues?.resolvedIssues || [];
  const comparison = s.comparison || {};
  const cls = s.classification || {};
  const sitemap = s.sitemap || [];

  const passedCount = testCases.filter(t => t.status === 'PASSED').length;
  const failedCount = testCases.filter(t => t.status === 'FAILED').length;
  const blockedCount = testCases.filter(t => t.status === 'BLOCKED').length;
  const skippedCount = testCases.filter(t => t.status === 'SKIPPED').length;
  const durationSec = s.startedAt && s.finishedAt
    ? Math.max(0, Math.round((new Date(s.finishedAt) - new Date(s.startedAt)) / 1000))
    : 0;

  const findings = s.analysis || {};
  const pf = findings.passFail || s.status || 'UNASSESSED';
  const pfClass = pf === 'PASS' ? 'ok' : pf === 'PARTIAL' ? 'warn' : pf === 'FAIL' ? 'bad' : '';

  const sitemapRows = sitemap
    .map(p => `<tr><td>${escapeHtml(p.name)}</td><td><code>${escapeHtml(p.url)}</code></td><td>${escapeHtml(p.navigationSource)}</td><td>${escapeHtml(p.pageCategory)}</td><td class="${p.explorationStatus === 'completed' ? 'ok' : p.explorationStatus === 'failed' ? 'bad' : 'muted'}">${escapeHtml(p.explorationStatus)}</td></tr>`)
    .join('');

  const tcRows = testCases
    .map(tc => {
      const stCls = tc.status === 'PASSED' ? 'ok' : tc.status === 'FAILED' ? 'bad' : 'warn';
      const kws = (tc.keywords || []).filter(Boolean).map(k => `<span class="kw-pill">${escapeHtml(k)}</span>`).join('');
      const ccHtml = tc.crossCheck
        ? `<br><small class="${tc.crossCheck.verified ? 'ok' : 'bad'}"><b>Cross-Check (${escapeHtml(tc.crossCheck.method)}):</b> ${tc.crossCheck.verified ? 'VERIFIED' : 'MISSED'} — ${escapeHtml(tc.crossCheck.reason)}</small>`
        : '';
      const beforeObs = tc.beforeObservation ? `<br><small class="muted"><b>Before:</b> ${escapeHtml(tc.beforeObservation)}</small>` : '';
      return `<tr>
        <td><b>${escapeHtml(tc.id)}</b><br><small class="muted">v${tc.version || 1}</small></td>
        <td><b>${escapeHtml(tc.name)}</b><br><small class="muted"><b>Stress:</b> ${escapeHtml(tc.feature)} · ${escapeHtml(tc.page)}</small>${kws ? `<div style="margin-top:4px">${kws}</div>` : ''}</td>
        <td><ol style="margin:0;padding-left:18px">${(tc.steps || []).map(st => `<li>${escapeHtml(st)}</li>`).join('')}</ol></td>
        <td>${highlightKeywords(tc.expectedResult)}</td>
        <td>${highlightKeywords(tc.actualResult)}${beforeObs}${ccHtml}${tc.failureExplanation ? `<br><small class="bad">${highlightKeywords(tc.failureExplanation)}</small>` : ''}</td>
        <td class="${stCls}"><b>${escapeHtml(tc.status)}</b><br><small>Retries: ${tc.retryCount || 0}</small></td>
      </tr>`;
    })
    .join('');

  const issueCards = [...activeIssues, ...resolvedIssues]
    .map(iss => {
      const stCls = iss.lifecycleState === 'RESOLVED' ? 'ok' : iss.lifecycleState === 'NEW' || iss.lifecycleState === 'REAPPEARED' ? 'bad' : 'warn';
      return `<article class="event">
        <div class="eventtop"><b>${escapeHtml(iss.id)} · ${escapeHtml(iss.title)}</b><span class="pill ${stCls}">${escapeHtml(iss.lifecycleState)} · ${escapeHtml(iss.severity)} (${escapeHtml(iss.priority)})</span></div>
        <p>${escapeHtml(iss.description)}<br>
        <b>Affected Page:</b> ${escapeHtml(iss.affectedPage)} · <b>Occurrences:</b> ${iss.occurrences || 1}</p>
        ${iss.expectedBehavior ? `<p><b>Expected:</b> ${escapeHtml(iss.expectedBehavior)}<br><b>Actual:</b> ${escapeHtml(iss.actualBehavior)}</p>` : ''}
        ${iss.reproductionSteps?.length ? `<p><b>Reproduction:</b> ${iss.reproductionSteps.map(escapeHtml).join(' → ')}</p>` : ''}
        ${iss.suggestedResolution ? `<p><b>Suggested Resolution:</b> ${escapeHtml(iss.suggestedResolution)}</p>` : ''}
      </article>`;
    })
    .join('');

  const compRows = (comparison.metricsComparison || [])
    .map(m => `<tr><td>${escapeHtml(m.metric)}</td><td>${escapeHtml(m.previous)}</td><td><b>${escapeHtml(m.current)}</b></td></tr>`)
    .join('');

  const tabHtml = tabs
    .map(t => {
      const inv = t.scrollInfo?.inventory || { buttons: [], links: [], optionsAndInputs: [], images: [], media: [] };
      const slices = t.scrollInfo?.slices || [];
      const bdw = t.bomDomWpt || {};
      const bom = bdw.bom || {};
      const dom = bdw.dom || {};
      const wpt = bdw.wpt || {};
      const medIntel = t.mediaIntelligence?.summary || {};
      const brokenImgs = inv.images.filter(i => i.broken);
      const brokenMed = inv.media.filter(m => m.broken);
      const suspLinks = inv.links.filter(l => l.suspicious);

      const shots = (t.scrollInfo?.screenshots || [])
        .map(sc => `<div><h4>${escapeHtml(sc.position.toUpperCase())} (y=${sc.scrollY}px)</h4><a href="${escapeHtml(rel(sc.file))}" target="_blank"><img src="${escapeHtml(rel(sc.file))}" loading="lazy"></a></div>`)
        .join('');

      const sectionRows = (t.sections || [])
        .map(sec => `<tr><td><b>${escapeHtml(sec.name)}</b></td><td>${escapeHtml(sec.purpose)}</td><td>${sec.interactiveElements} interactive / ${sec.mediaElements} media</td><td>${escapeHtml((sec.headings || []).join(', ') || '—')}</td></tr>`)
        .join('');

      const sliceRows = slices
        .map(sl => `<tr><td>${sl.slice}</td><td>${sl.scrollY}px</td><td>${sl.buttons}</td><td>${sl.links}</td><td>${sl.optionsAndInputs}</td><td>${sl.images}</td><td>${sl.media}</td></tr>`)
        .join('');

      const parityBlocks = (t.apiParity || [])
        .map(p => {
          const pCls = p.parityStatus === 'ALL_VISIBLE' ? 'ok' : p.parityStatus === 'PARTIAL_OR_BROKEN' ? 'warn' : 'bad';
          const itemRows = (p.itemComparisons || [])
            .map(c => `<tr><td>${c.index}</td><td>${escapeHtml(c.apiText)}</td><td>${c.apiImage ? `<small><code>${escapeHtml(c.apiImage.slice(0, 90))}</code></small>` : '—'}</td><td class="${c.textMatched ? 'ok' : 'bad'}">${c.textMatched ? `Matched (${escapeHtml(c.matchedToken)})` : 'Missing'}</td><td class="${c.imageStatus === 'valid_and_visible' ? 'ok' : c.imageStatus === 'none_in_api' ? 'muted' : 'warn'}">${escapeHtml(c.imageStatus)}</td></tr>`)
            .join('');
          return `<div style="margin:12px 0;padding:12px;background:#0b1727;border:1px solid #293d54;border-radius:10px">
            <div class="eventtop"><code>${escapeHtml(p.apiUrl)}</code> <span class="${pCls}">${escapeHtml(p.parityStatus)}</span></div>
            <p><small>HTTP ${escapeHtml(p.httpStatus)} · JSON Path: <code>${escapeHtml(p.arrayPath)}</code> · API Items: <b>${p.apiItemCount}</b> · Text Visible: <b>${p.visibleInFrontendCount}/${p.checkedItemCount}</b> · Images Valid: <b>${p.imageMatchedCount}</b> · Broken Images: <b>${p.brokenImageCount}</b></small></p>
            ${itemRows ? `<details><summary style="cursor:pointer;color:#80e4dc">Inspect item-by-item API vs Frontend comparison (${p.itemComparisons.length} items)</summary><table><thead><tr><th>#</th><th>API Word / Title</th><th>API Image</th><th>Frontend Text</th><th>Frontend Image / Asset API</th></tr></thead><tbody>${itemRows}</tbody></table></details>` : ''}
          </div>`;
        })
        .join('');

      const formRows = (t.formResult?.interactions || [])
        .map(f => `<tr><td>${escapeHtml(f.field)}</td><td><code>${escapeHtml(f.value)}</code></td><td class="${f.outcome === 'filled' ? 'ok' : 'bad'}">${escapeHtml(f.outcome)}${f.submitted ? ' (submitted)' : ''}${f.error ? ` · ${escapeHtml(f.error)}` : ''}</td></tr>`)
        .join('');

      const formShots = t.formResult?.tested
        ? `<div class="pair"><div><h4>Before LLM Input</h4><a href="${escapeHtml(rel(t.formResult.beforeScreenshot))}" target="_blank"><img src="${escapeHtml(rel(t.formResult.beforeScreenshot))}" loading="lazy"></a></div><div><h4>After LLM Input</h4><a href="${escapeHtml(rel(t.formResult.afterScreenshot))}" target="_blank"><img src="${escapeHtml(rel(t.formResult.afterScreenshot))}" loading="lazy"></a></div></div>`
        : '';

      return `<article class="event">
        <div class="eventtop"><b>Page ${t.step} · ${escapeHtml(t.label)}</b><span class="${t.navError ? 'bad' : 'ok'}">${t.navError ? 'Nav Error' : 'Scanned'}</span></div>
        <p><b>URL:</b> ${escapeHtml(t.url)} · <b>Title:</b> ${escapeHtml(t.title || '—')} · <b>Source:</b> ${escapeHtml(t.navigationSource || 'entry')}<br>
        <b>Scroll Depth:</b> ${t.scrollInfo?.maxScrollHeight || 0}px (${t.scrollInfo?.totalScrollSteps || 0} viewport slices) · <b>DOM Nodes:</b> ${dom.totalNodes || 0} · <b>A11y Nodes:</b> ${dom.accessibilityTreeNodes || 0} · <b>Horizontal Overflow:</b> <span class="${dom.horizontalOverflow ? 'warn' : 'ok'}">${dom.horizontalOverflow ? 'YES' : 'No'}</span></p>
        ${t.navError ? `<p class="bad"><b>Navigation error:</b> ${escapeHtml(t.navError)}</p>` : ''}
        <div class="metrics">
          <div class="metric"><span class="muted">Buttons</span><b>${inv.buttons.length}</b></div>
          <div class="metric"><span class="muted">Links (Suspicious)</span><b>${inv.links.length} (${suspLinks.length})</b></div>
          <div class="metric"><span class="muted">Options &amp; Inputs</span><b>${inv.optionsAndInputs.length}</b></div>
          <div class="metric"><span class="muted">Images (Broken)</span><b>${inv.images.length} (${brokenImgs.length})</b></div>
          <div class="metric"><span class="muted">Media (Broken)</span><b>${inv.media.length} (${brokenMed.length})</b></div>
          <div class="metric"><span class="muted">Asset Sources</span><b>${medIntel.staticLocal || 0} local · ${medIntel.cdnOrRemote || 0} CDN · ${medIntel.apiGenerated || 0} API</b></div>
        </div>

        <h3>Section Breakdown</h3>
        ${sectionRows ? `<table><thead><tr><th>Section</th><th>Purpose</th><th>Elements</th><th>Headings</th></tr></thead><tbody>${sectionRows}</tbody></table>` : '<p class="muted">No distinct landmark sections detected.</p>'}

        <h3>BOM, DOM &amp; WPT Web Performance</h3>
        <p><small>
          <b>BOM:</b> Viewport ${escapeHtml(bom.viewport || '—')}, Screen ${escapeHtml(bom.screen || '—')}, DPR ${escapeHtml(bom.devicePixelRatio || 1)}, Online=${escapeHtml(bom.onLine)}<br>
          <b>DOM:</b> Landmarks (header=${dom.landmarks?.header || 0}, nav=${dom.landmarks?.nav || 0}, main=${dom.landmarks?.main || 0}, footer=${dom.landmarks?.footer || 0}), H1=${dom.headings?.h1 || 0} ${dom.missingH1 ? '<span class="warn">(Missing H1)</span>' : ''}, ARIA=${dom.ariaElements || 0}, A11y nodes=${dom.accessibilityTreeNodes || 0}${dom.accessibilityRoles && Object.keys(dom.accessibilityRoles).length ? ` (${Object.entries(dom.accessibilityRoles).sort((a,b)=>b[1]-a[1]).slice(0,8).map(([r,c])=>`${escapeHtml(r)}:${c}`).join(', ')})` : ''}<br>
          <b>WPT Timing:</b> TTFB=${wpt.navigation?.ttfbMs ?? '—'}ms · FCP=${wpt.paint?.firstContentfulPaintMs ?? '—'}ms · LCP=${wpt.paint?.lcpMs ?? '—'}ms · DOMLoaded=${wpt.navigation?.domContentLoadedMs ?? '—'}ms · Load=${wpt.navigation?.loadEventMs ?? '—'}ms · Resources=${wpt.resources?.totalCount ?? 0} (${wpt.resources?.totalTransferKB ?? 0} KB)
        </small></p>

        <details style="margin:10px 0">
          <summary style="cursor:pointer;color:#80e4dc">Viewport-by-viewport scan &amp; full element inventory (${slices.length} slices)</summary>
          <table><thead><tr><th>Slice</th><th>Scroll Y</th><th>Buttons</th><th>Links</th><th>Options/Inputs</th><th>Images</th><th>Media</th></tr></thead><tbody>${sliceRows}</tbody></table>
          <h4>Buttons (${inv.buttons.length})</h4>
          <ul>${inv.buttons.slice(0, 60).map(b => `<li><code>${escapeHtml(b.role)}</code> ${escapeHtml(b.text)}${b.disabled ? ' <small class="muted">(disabled)</small>' : ''}</li>`).join('') || '<li class="muted">None</li>'}</ul>
          <h4>Links (${inv.links.length})</h4>
          <ul>${inv.links.slice(0, 60).map(l => `<li>${escapeHtml(l.text)} → <code>${escapeHtml(l.href)}</code>${l.suspicious ? ' <span class="warn">[suspicious]</span>' : ''}</li>`).join('') || '<li class="muted">None</li>'}</ul>
          <h4>Options &amp; Inputs (${inv.optionsAndInputs.length})</h4>
          <ul>${inv.optionsAndInputs.slice(0, 60).map(o => `<li><code>${escapeHtml(o.tag)}[${escapeHtml(o.type)}]</code> ${escapeHtml(o.label)}${o.options?.length ? ` · Options: [${o.options.map(escapeHtml).join(', ')}]` : ''}</li>`).join('') || '<li class="muted">None</li>'}</ul>
          <h4>Images (${inv.images.length})</h4>
          <ul>${inv.images.slice(0, 60).map(img => `<li><code>${escapeHtml(img.naturalSize)}</code> (rendered ${escapeHtml(img.renderedSize)}) · ${escapeHtml(img.src)} · <span class="${img.broken ? 'bad' : 'ok'}">${img.broken ? 'BROKEN' : 'OK'}</span></li>`).join('') || '<li class="muted">None</li>'}</ul>
          <h4>Media Elements (${inv.media.length})</h4>
          <ul>${inv.media.slice(0, 30).map(m => `<li><code>${escapeHtml(m.tag)}</code> ${escapeHtml(m.src)} · <span class="${m.broken ? 'bad' : 'ok'}">${escapeHtml(m.status)}</span></li>`).join('') || '<li class="muted">None</li>'}</ul>
        </details>

        <details style="margin:10px 0">
          <summary style="cursor:pointer;color:#80e4dc">Full DOM Interactive Element Inventory — discovered via complete DOM walk (${(t.elements?.detailed || []).length} elements)</summary>
          <table><thead><tr><th>ID</th><th>Type / Role</th><th>Accessible Name</th><th>Selector</th><th>In Viewport</th><th>State</th></tr></thead><tbody>
          ${(t.elements?.detailed || []).map(el => `<tr>
            <td><code>${escapeHtml(el.id)}</code></td>
            <td><code>${escapeHtml(el.type)}</code></td>
            <td>${escapeHtml(el.accessibleName || '(unlabeled)')}</td>
            <td><code>${escapeHtml(el.selector || '—')}</code>${el.href ? ` → <a href="${escapeHtml(el.href)}" target="_blank"><small>${escapeHtml(el.href.slice(0, 60))}</small></a>` : ''}</td>
            <td class="${el.inViewport ? 'ok' : 'muted'}">${el.inViewport ? '✓ Visible' : 'Off-screen'}</td>
            <td>${el.disabled ? '<span class="bad">Disabled</span>' : '<span class="ok">Active</span>'}</td>
          </tr>`).join('') || '<tr><td colspan="6">No interactive elements detected.</td></tr>'}
          </tbody></table>
          <h4>Element Type Counts</h4>
          <div class="metrics">${Object.entries(t.elements?.counts || {}).map(([k,v]) => `<div class="metric"><span class="muted">${escapeHtml(k)}</span><b>${v}</b></div>`).join('')}</div>
        </details>

        <h3>Top-to-Bottom Scan Screenshots</h3>
        <div class="trio">${shots || '<p class="muted">No screenshots captured.</p>'}</div>

        <h3>API Logger vs Frontend Word &amp; Image Comparison</h3>
        ${parityBlocks || '<p class="muted">No JSON array APIs detected on this page.</p>'}

        <h3>Form &amp; Interactive Controls Testing</h3>
        ${formRows ? `<table><thead><tr><th>Field</th><th>Test Value</th><th>Result</th></tr></thead><tbody>${formRows}</tbody></table>${formShots}` : `<p class="muted">${escapeHtml(t.formResult?.reason || 'No fillable inputs found.')}</p>`}
      </article>`;
    })
    .join('');

  const netRows = (s.networkEvents || [])
    .slice(0, 120)
    .map(n => `<tr><td>${escapeHtml(n.time)}</td><td><code>${escapeHtml(n.target)}</code></td><td class="${n.outcome === 'success' ? 'ok' : 'bad'}">${escapeHtml(n.responseStatus || n.outcome)}</td><td>${n.durationMs ? `${n.durationMs}ms` : '—'}</td><td>${n.apiData ? `${n.apiData.totalCount} items (${escapeHtml(n.apiData.arrayPath)})` : '—'}</td></tr>`)
    .join('');

  return `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Autonomous AI Website Testing Report</title><style>${REPORT_CSS}</style></head><body>
  <header>
    <h1>Autonomous AI Website Testing &amp; Intelligence Report (Pass #${s.passNumber || 1})</h1>
    <p>
      ${s.automationScript?.steps?.length ? `<button id="rerunAutotest" type="button">▶ Re-run / Replay This Automation (Pass #${(s.passNumber || 1) + 1})</button> <span id="retestStatus" class="muted"></span> ` : ''}
      <a href="/" style="margin-left:10px">← Back to Dashboard</a> · <span class="muted">Execution ID: <code>${escapeHtml(s.id)}</code> · Created ${escapeHtml(s.finishedAt || stamp())} · Duration: ${durationSec}s</span>
    </p>
    <p><span class="pill ${pfClass}">${escapeHtml(pf)}</span> <span class="pill">${escapeHtml(cls.category || 'Unclassified')} (${escapeHtml(cls.confidence || 'medium')} confidence)</span></p>
    <p><b>Website URL:</b> ${escapeHtml(s.startUrl)}<br><b>Classification Reasoning:</b> ${escapeHtml(cls.reasoning || '—')}</p>
    ${s.automationScript?.steps?.length ? `<details style="margin:10px 0"><summary style="cursor:pointer;color:#80e4dc">View JSON Automation Script (${s.automationScript.steps.length} recorded steps) · <a href="automation-script.json" download>Download JSON</a></summary><pre>${escapeHtml(JSON.stringify(s.automationScript, null, 2))}</pre></details>` : ''}
    <div class="metrics">
      <div class="metric"><span class="muted">Pages Discovered / Tested</span><b>${sitemap.length} / ${tabs.length}</b></div>
      <div class="metric"><span class="muted">Test Cases (Pass / Fail)</span><b>${testCases.length} (${passedCount} / ${failedCount})</b></div>
      <div class="metric"><span class="muted">Blocked / Skipped</span><b>${blockedCount} / ${skippedCount}</b></div>
      <div class="metric"><span class="muted">Active Issues (Resolved)</span><b>${activeIssues.length} (${resolvedIssues.length})</b></div>
      <div class="metric"><span class="muted">Console / Page Errors</span><b>${(s.consoleErrors || []).length} / ${(s.pageErrors || []).length}</b></div>
    </div>
  </header>

  <section class="panel">
    <h2>1. Executive Summary</h2>
    <p>${escapeHtml(findings.summary || s.analysisError || 'Execution completed.')}</p>
  </section>

  <section class="panel">
    <h2>2. Website Discovery &amp; Sitemap (${sitemap.length} routes/tabs)</h2>
    <table><thead><tr><th>Name</th><th>URL</th><th>Source</th><th>Category</th><th>Status</th></tr></thead><tbody>${sitemapRows || '<tr><td colspan="5">No routes discovered.</td></tr>'}</tbody></table>
  </section>

  <section class="panel">
    <h2>3. Page-by-Page Analysis (${tabs.length} pages tested)</h2>
    ${tabHtml || '<p>No pages were scanned.</p>'}
  </section>

  <section class="panel">
    <h2>4. Test Execution Results (${testCases.length} deduplicated test cases)</h2>
    <table><thead><tr><th>ID</th><th>Test Name</th><th>Steps</th><th>Expected</th><th>Actual</th><th>Status</th></tr></thead><tbody>${tcRows || '<tr><td colspan="6">No test cases generated.</td></tr>'}</tbody></table>
  </section>

  <section class="panel">
    <h2>5. API &amp; Network Analysis</h2>
    <table><thead><tr><th>Time</th><th>Request</th><th>Status</th><th>Duration</th><th>JSON Array Data</th></tr></thead><tbody>${netRows || '<tr><td colspan="5">No network API calls recorded.</td></tr>'}</tbody></table>
  </section>

  <section class="panel">
    <h2>6. Bugs &amp; Persistent Issues (${activeIssues.length} active · ${resolvedIssues.length} resolved)</h2>
    ${issueCards || '<p class="ok">No verified bugs or issues detected in this execution.</p>'}
  </section>

  <section class="panel">
    <h2>7. AI Observations</h2>
    <ul>${(Array.isArray(findings.observations) ? findings.observations : []).map(x => `<li>${highlightKeywords(x)}</li>`).join('') || '<li class="muted">No additional AI observations.</li>'}</ul>
  </section>

  <section class="panel">
    <h2>8. Historical Comparison &amp; Side-by-Side Diff</h2>
    <p>${escapeHtml(comparison.summary || 'No previous baseline available.')}</p>
    ${compRows ? `<table><thead><tr><th>Metric</th><th>Previous Run</th><th>Current Run</th></tr></thead><tbody>${compRows}</tbody></table>` : ''}
    ${(comparison.newFailures || []).length ? `<p class="bad"><b>New Regressions:</b> ${comparison.newFailures.map(escapeHtml).join('; ')}</p>` : ''}
    ${(comparison.fixedFailures || []).length ? `<p class="ok"><b>Fixed Since Last Run:</b> ${comparison.fixedFailures.map(escapeHtml).join('; ')}</p>` : ''}
    ${(comparison.perfRegressions || []).length ? `<p class="warn"><b>Performance Regressions:</b> ${comparison.perfRegressions.map(escapeHtml).join('; ')}</p>` : ''}
    ${(comparison.newPages || []).length ? `<p class="ok"><b>New Pages Discovered:</b> ${comparison.newPages.map(escapeHtml).join(', ')}</p>` : ''}
    ${(comparison.removedPages || []).length ? `<p class="warn"><b>Pages No Longer Detected:</b> ${comparison.removedPages.map(escapeHtml).join(', ')}</p>` : ''}

    ${(() => {
      /* Side-by-side page diff: current tabs vs previous page snapshots in comparison */
      const prevPageMap = new Map((comparison.previousPageSnapshots || []).map(p => [p.url, p]));
      const humanRunData = s.humanRunComparison || null;
      const rows = tabs.map(t => {
        const prev = prevPageMap.get(t.url);
        const prevButtons = prev?.buttonCount ?? '—';
        const prevImages = prev?.imageCount ?? '—';
        const prevBroken = prev?.brokenImages ?? '—';
        const prevTtfb = prev?.ttfbMs ?? '—';
        const curButtons = t.scrollInfo?.inventory?.buttons?.length ?? 0;
        const curImages = t.scrollInfo?.inventory?.images?.length ?? 0;
        const curBroken = (t.scrollInfo?.inventory?.images || []).filter(i => i.broken).length;
        const curTtfb = t.bomDomWpt?.wpt?.navigation?.ttfbMs ?? '—';
        const delta = (cur, pv) => {
          if (pv === '—' || cur === '—') return '';
          const d = cur - pv;
          if (d === 0) return '';
          return `<span class="${d > 0 ? 'ok' : 'bad'}"> (${d > 0 ? '+' : ''}${d})</span>`;
        };
        return `<tr>
          <td><b>${escapeHtml(t.label)}</b><br><small><code>${escapeHtml(t.url)}</code></small></td>
          <td>${escapeHtml(String(curButtons))}${delta(curButtons, prevButtons)}</td>
          <td>${curImages} (${curBroken > 0 ? `<span class="bad">${curBroken} broken</span>` : '<span class="ok">0 broken</span>'})${delta(curImages, prevImages)}</td>
          <td>${curTtfb === '—' ? '—' : curTtfb + 'ms'}${delta(typeof curTtfb === 'number' ? curTtfb : NaN, prevTtfb)}</td>
          <td class="${t.navError ? 'bad' : 'ok'}">${t.navError ? 'Failed' : 'OK'}</td>
        </tr>`;
      }).join('');
      if (!rows) return '';
      return `<h3>Page-by-Page Element Diff (Current vs Previous Run)</h3>
      <table><thead><tr><th>Page</th><th>Buttons</th><th>Images</th><th>TTFB</th><th>Nav</th></tr></thead><tbody>${rows}</tbody></table>`;
    })()}

    ${(() => {
      /* Human-recorded run vs current autotest side-by-side comparison */
      const human = s.humanRunComparison;
      if (!human) return '<p class="muted">No human-recorded run available for comparison. After recording a human test, replay it to generate a side-by-side diff here.</p>';
      const diffs = human.diffs || [];
      const diffRows = diffs.map(d => `<tr>
        <td><b>${escapeHtml(d.kind)}</b></td>
        <td>${escapeHtml(String(d.autotest ?? '—'))}</td>
        <td>${escapeHtml(String(d.human ?? '—'))}</td>
        <td class="${d.match ? 'ok' : 'warn'}">${d.match ? '✓ Match' : '≠ Differs'}</td>
      </tr>`).join('');
      return `<h3>Autotest vs Human-Recorded Run — Side-by-Side Diff</h3>
      <div class="pair" style="gap:8px;margin-bottom:12px">
        <div style="background:#0b1727;border:1px solid #293d54;border-radius:10px;padding:12px">
          <b>🤖 Autonomous Autotest</b><br>
          <small class="muted">Run ID: ${escapeHtml(human.autotestRunId || s.id)}</small><br>
          Pages tested: <b>${human.autotestPages ?? tabs.length}</b> · 
          Test cases: <b>${human.autotestTestCases ?? testCases.length}</b> · 
          Passed: <b>${human.autotestPassed ?? testCases.filter(t=>t.status==='PASSED').length}</b>
        </div>
        <div style="background:#0b1727;border:1px solid #293d54;border-radius:10px;padding:12px">
          <b>👤 Human-Recorded Run</b><br>
          <small class="muted">Run ID: ${escapeHtml(human.humanRunId || '—')}</small><br>
          Steps recorded: <b>${human.humanSteps ?? '—'}</b> · 
          Actions: <b>${human.humanActions ?? '—'}</b> · 
          Recorded: <b>${escapeHtml(human.humanRecordedAt || '—')}</b>
        </div>
      </div>
      ${diffs.length ? `<table><thead><tr><th>Dimension</th><th>Autotest</th><th>Human Run</th><th>Match</th></tr></thead><tbody>${diffRows}</tbody></table>` : '<p class="muted">Detailed diff will appear after the first human-recorded replay is compared against this run.</p>'}`;
    })()}
  </section>

  <section class="panel">
    <h2>9. Recommendations, Final Assessment &amp; Video</h2>
    <h3>Recommendations</h3><ul>${list(findings.recommendations) || '<li class="muted">None</li>'}</ul>
    <h3>Final Assessment</h3><p>${escapeHtml(findings.finalAssessment || 'See executive summary and test execution results above.')}</p>
    ${s.autotestVideoPath ? `<p><a href="${escapeHtml(path.relative(s.dir, s.autotestVideoPath).split(path.sep).join('/'))}" target="_blank">Watch full autonomous test session video</a></p>` : ''}
    ${s.processingError ? `<p class="bad"><b>Pipeline error:</b> ${escapeHtml(s.processingError)}</p>` : ''}
  </section>
  <script>
    document.getElementById('rerunAutotest')?.addEventListener('click', async () => {
      const b = document.getElementById('rerunAutotest'), st = document.getElementById('retestStatus');
      b.disabled = true; st.textContent = 'Replaying saved JSON automation script in Firefox…';
      try {
        const r = await fetch('/api/reports/${encodeURIComponent(s.id)}/retest', { method: 'POST' });
        const d = await r.json();
        if (!r.ok) throw new Error(d.error || 'Retest failed');
        st.innerHTML = 'Pass #' + d.passNumber + ' completed (' + d.status + '). <a href="' + d.reportUrl + '">Open Pass #' + d.passNumber + ' Report →</a>';
        window.open(d.reportUrl, '_blank');
      } catch (e) { st.textContent = 'Error: ' + e.message; b.disabled = false; }
    });
  </script>
  </body></html>`;
}

module.exports = { makeReport, makeAutotestReport };
