# AutoTest Studio • product and verification plan

## Decision the product must support

A QA engineer needs to answer four questions before signing off a website change. Which behavior was verified? Which HTTP calls failed during it? What changed since the baseline? Can another person repeat the test with the same inputs? A completed job answers none of these on its own.

## Workflow and dashboard

| Surface | Controls and purpose | Result and recovery |
|---|---|---|
| Overview | Select a saved run, refresh, inspect outcomes and evidence availability | Separate case and HTTP counts, explicit denominator, missing evidence, quick links |
| Test workspace | URL, scope, selector, discovery, manual recording, optional LLM | Inspect nodes and safe actions before authorizing interaction |
| Test plan | Filter, select all or subset, review input and output | Named steps, target selectors and test data. Review a runtime candidate before treating it as an assertion |
| Live activity | Progress, stop, search, pause, program, functions, model, errors | Time-stamped evidence and partial outcomes. Stop at a step boundary |
| Cases | Status and text filters, case evidence, API correlation, replay | Trace a failure to the exact selector, expected condition, actual observation and screenshot |
| API analytics | Run picker, requests, endpoints, HTTP errors, p95, waterfall, category filters | Diagnose latency or failure, download a case collection and environment |
| REST client | Capture, edit, inspect response, save templates | Review writes, restore missing inputs and credentials locally |
| Reports & replay | Baseline, previous run, case subset, HTML, print/PDF, CSV, JSON | New report per execution. Preserve earlier runs. Review changed fields, values and clock differences |
| LLM playground | Test local connection, inspect request and output | Optional narrative. Deterministic evidence controls the verdict |

Use visible text and keyboard focus, compact cards with explicit units, text labels alongside color, a single column at 320 CSS pixels and contained scrolling for inherently wide timelines. Empty history must point to a first test. Incomplete runs and absent files must be distinguishable from zero failures.

## Execution contract

1. Use an authorized sandbox. Record the environment, expected business result, data owner, browser, timezone and test data version. Start each independent scenario in a clean context. Preserve state within dependent steps. Separate repeatable checks from exploratory actions.
2. Generate a reviewable plan from rendered markup, explicit ARIA references, form ancestry and observed mutations. Prefer accessible names or stable test IDs. Include positive, empty, no-result, disabled and delayed-response cases. Ignore unrelated ticker updates. Do not silently upgrade observations to passes.
3. Capture source A before interaction, verify the expected change on B and attach targeted evidence. Verify navigation and return. Record timing, status and errors before asking a model to summarize. Missing or ambiguous evidence needs investigation.
4. Associate fetch/XHR requests by the active case at request start. This is correlation. Compare explicit JSON paths with UI values when supplied. A successful HTTP response alone does not prove correct data. Deduplicate on method, origin and normalized path. Report total calls separately. Only a supplied contract supports a coverage denominator.
5. Compare response times under matching browser, cache and network conditions. Report sample counts, p50/p95, failures, TTFB, DOM ready and load. Treat HTTP Date as approximate. Check business timestamps with declared format, timezone, holidays and freshness policy. A market close time can be intentionally old.
6. Export Postman v2.1 templates. Restore session-specific data locally. Run reviewed requests in order in an isolated environment. Keep negative controls separate from release requests. Never put live credentials in a report.
7. Publish completed status after writing evidence. Compare new, removed and changed data with baseline and previous runs. Report pending, failed and skipped separately. Block sign-off for unresolved critical flows, incomplete evidence or unexplained regressions.

## Representative acceptance scenarios

| Scenario | Action | Expected evidence |
|---|---|---|
| Search | Use a known symbol while a ticker updates | Correct result region changes, source and result proof, mapped response when available |
| Empty result | Use an approved no-match input | Explicit empty state, no stale rows |
| Navigation | Open a link and return | Destination URL, heading, HTTP status and restored source |
| Data freshness | Compare a fixed offset timestamp and a deliberately stale sample | Offset and direction, tolerance, assertion result |
| API | Mock 200, delayed 200, 401 and 500 | Four distinct classifications, timestamps, waterfall and HTTP failures |
| Replay | Rerun one case with one changed row | New run ID, original evidence retained, changed row highlighted |
| Missing evidence | Remove a test fixture artifact | No broken quick link or green sign-off |
| Privacy | Supply dummy tokens | No secret value in saved REST template or Postman export |
| Model offline | Disable the model | Evidence and verdict still available |

## Delivery sequence and score defined before implementation

First fix report finalization and publish a compact run summary. Next build the overview, case triage and API views with direct evidence links. Then verify with browser automation, regression tests and a real collection runner on loopback. Publish the test record alongside the code.

The local acceptance rubric has 20 binary checks worth 0.5 each. A skipped or unverified check scores zero. The target is 19/20. This measures the defined local workflow only. A critical data loss, unauthorized write or invented pass blocks release regardless of score.

| Group | Checks |
|---|---|
| Web automation | 1. Discover a related control. 2. Rank a delayed result ahead of a ticker. 3. Execute only selected cases. 4. Verify link destination and return. 5. Replay a single case. |
| Evidence | 6. Capture targeted output proof. 7. Compare three runs. 8. Verify clock offsets. 9. Keep inconclusive cases separate. 10. Show missing artifacts and withhold readiness. |
| API | 11. Capture success and failure. 12. Separate four health classifications. 13. Filter a waterfall by case. 14. Validate exported collection schema. 15. Execute exported Postman tests against controlled positive and negative cases. |
| Operations | 16. Verify overview and case navigation on desktop and narrow screens. 17. Export spreadsheet-safe case CSV. 18. Exclude dummy secrets from templates. 19. Exercise offline host restrictions. 20. Run the installed package on the target Windows air-gapped workstation. |

Production acceptance additionally requires named business owners, an approved NSE staging data set and contract, a real local model check where enabled, browser compatibility, restricted local access, retention policy, failure recovery, load budgets and signed QA review. These remain external validation tasks. Do not extrapolate a local score to production.

## Design references

- [Playwright best practices](https://playwright.dev/docs/best-practices) informed isolated workflows and user-visible assertions.
- [Playwright Trace Viewer](https://playwright.dev/docs/trace-viewer) informed the action, timing and network evidence model. AutoTest uses its own evidence files.
- [Postman Collection Runner](https://learning.postman.com/docs/collections/running-collections/intro-to-collection-runs/) informed scoped request selection and test outcomes.
- [OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.0.html) informs operation identity and coverage limitations.
- [WCAG reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) informed the 320 CSS pixel layout check. This is not an accessibility certification.
