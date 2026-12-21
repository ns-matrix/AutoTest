# AutoTest acceptance record • 21 December 2026

**Local workflow acceptance 19/20 (9.5/10). Production approval pending.** This is an internal binary checklist from [PRODUCT_PLAN.md](PRODUCT_PLAN.md), not an independent rating, code coverage figure or estimate of site-wide accuracy. Passing tests do not guarantee future reliability.

The runner used Python 3.12.16, Playwright 1.62.0, Chromium 158 and Newman 6.2.3. Browser tests used loopback sites, synthetic responses and a mocked NSE page. This record contains no live NSE results.

| # | Check | Evidence | Outcome |
|---|---|---|---|
| 1 | Related control | test_api.py header fixture detects search, button and home | Pass |
| 2 | Delayed result | test_runtime.py uses a 100 ms ticker and 1100 ms delay | Pass |
| 3 | Selected cases | test_selector_browser.py checks a filtered run with unrelated queued CSS | Pass |
| 4 | Navigation | Same-tab and new-tab detail pages followed by the original page element | Pass |
| 5 | Replay | TC-002 replay includes its setup and the selected case | Pass |
| 6 | Targeted proof | test_runtime.py asserts the changed output image exists | Pass |
| 7 | Baseline analysis | test_analysis.py checks three different IDs, 5 to 3 records and immutable baseline HTML | Pass |
| 8 | Time | test_workflow.py verifies UTC midnight rollover, IST and invalid input | Pass |
| 9 | Verdict accounting | test_dashboard.py verifies one pass, one failure and one inconclusive case produce 50% among two decided cases | Pass |
| 10 | Missing evidence | Missing proof.jpg produces a warning and no screenshot link | Pass |
| 11 | HTTP capture | test_api.py verifies successful response and 404 in different case steps | Pass |
| 12 | Classification | test_scout.py separates healthy, slow, 401 and 500 | Pass |
| 13 | Timeline | test_scout.py checks overlapping requests, case and error filters, missing timestamps | Pass |
| 14 | Postman schema | Filtered collection passes local v2.1 schema validation | Pass |
| 15 | Postman execution | Newman executed the exported requests against the four local controls below | Pass |
| 16 | Responsive navigation | test_dashboard.py checks all four overview tabs at 1280 and 320 CSS pixels and drills into failures | Pass |
| 17 | Case CSV | Formula-like expected text is prefixed to prevent spreadsheet evaluation | Pass |
| 18 | Template privacy | Dummy query tokens and header values excluded in test_workbench.py and test_api.py | Pass |
| 19 | Offline policy | test_workflow.py and test_workbench.py exercise offline restrictions. This is application-level verification | Pass |
| 20 | Isolated Windows install | No access to the target workstation, firewall or internal approvals | Unverified |

## Collection execution

The sample collection and its environment were run in Newman against the included mock server. The fixture intentionally returns errors. Of 16 assertions, 13 passed and 3 failed exactly as designed. A zero-exit requirement on this negative-control collection would conceal a broken test if those failures disappeared.

| Request | HTTP | Expected failed assertion |
|---|---:|---|
| GET /ok | 200 | None |
| GET /slow | 200 | Latency above 1,000 ms |
| GET /auth | 401 | HTTP success |
| GET /broken | 500 | HTTP success |

The repeatable verifier starts a fresh loopback fixture on an ephemeral port and generates a status-and-latency collection. It checks the expected failures by name, response codes and exit status. It never executes arbitrary saved collections.

## Target acceptance procedure

1. Preserve local edits before updating. Record the branch, commit, machine and Python version. Provision a clean Windows 3.12 environment, browser and Newman from approved staging media using API_SCOUT.md.
2. On the restricted workstation, run VERIFY_WINDOWS.cmd. Ensure loopback is permitted and external traffic is denied. Review network logs separately. A skipped check remains unverified.
3. Start Studio bound to 127.0.0.1. On an approved test target, capture a search and its expected output. Repeat it once with known changed data. Confirm a fresh report, baseline preservation, correct timezone, matching case screenshots, request timeline, exported environment and run history.
4. Validate access, retention and deletion of screenshots, test inputs and report files. Check the local model with synthetic data if enabled. Compare a sample of API timestamps against browser developer tools and the service log. Record accepted deviations.
5. Record tester name, environment, date, command output and evidence paths before updating item 20. Production rollout also needs the independent business and security checks in the plan.

## Known limits

No live organization endpoints, actual user credentials, public NSE traffic, external model or physical Windows air-gap were tested here. API traffic may include unrelated background calls. The overview summarizes available evidence and does not certify business correctness. Latency is environment-dependent. Old reports may lack CSV or other newer files. Re-run to obtain new artifacts. Dependency warnings were observed for the pytest plugin and Starlette TestClient.

## Test execution summary

The final Python regression run passed 50 tests with two dependency warnings in 80.65 seconds. The standalone selector browser workflow exited successfully, including single-case replay, bulk selection and export download. The verification runner also completed against the initial 32-test workspace. An additional 18 existing GitHub feature tests were then included in the final regression run. Their carousel check exposed a missing evidence selector and inclusion of a destructive label. Discovery was corrected and that test was retained unchanged.
