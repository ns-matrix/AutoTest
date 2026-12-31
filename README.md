<p align="center"><img src="assets/logo.svg" width="112" alt="QA Automation logo"></p>
<h1 align="center">QA Automation</h1>
<p align="center"><strong>Website testing · Browser automation · API testing · Evidence and analytics</strong></p>
<p align="center"><a href="https://github.com/ns-matrix/AutoTest">Source</a> · <a href="https://github.com/ns-matrix/AutoTest/issues">Issues</a> · <a href="https://github.com/ns-matrix/AutoTest/actions">Actions</a></p>

**New** · [Offline setup, clock checks, logs and per-case replay](OFFLINE.md)

**NSE India** · [Website QA profile and selector dictionary](skills/nse-website-qa/SKILL.md)

## Overview

QA Automation is the new display name for AutoTest. The repository, environment variables, REST request headers, saved report paths and replay compatibility remain unchanged.

Experimental local website testing workspace using Python, FastAPI and Playwright, with optional OpenAI-compatible model integration.

## Architecture

```text
Browser dashboard → FastAPI → Playwright → Authorized target
                         ├─ Evidence and reports
                         └─ Optional LLM gateway
```

## Getting started (Windows)

Run `RUN_WINDOWS.cmd`, then open http://127.0.0.1:3030. Install browser binaries with `python -m playwright install chromium` in the virtual environment if needed. Install pytest separately and run `python -m pytest -q` for unit checks.

## Frontend design system

The Studio, developer report, REST client and live logs share a local stylesheet
(`studio_ui.css`) served by FastAPI. The node explorer keeps an inline theme so
saved HTML and the sandboxed explorer work without a server or internet access.

- Primary actions use `class="primary"`; secondary buttons are the default,
  low-priority actions use `class="ghost"`, and stop/clear actions can use `class="danger"`.
- Controls have consistent spacing, visible keyboard focus, hover and pressed states,
  disabled styles, and reduced-motion support.
- The cross-page navigation includes real backend and model-connection status.
  The workspace exposes Test assistant, Test workspace, LLM playground, Live activity,
  Reports & replay and Settings directly.
- The workspace and developer report use the full browser width. Saved report documents expand inline with the page rather than using a fixed-height nested scrollbar. Open standalone for a separate window; print styling is unchanged. Graph/log panes keep their own bounded scrolling when useful.
- No Tailwind CDN, npm build, external fonts, or new runtime dependencies are needed.
  Saved reports remain compatible; test execution still requires authorization for recorded interactions.

For the UI regression check on Windows (with the normal project environment active):

```bat
set AUTOTEST_BROWSER=C:\Program Files\Google\Chrome\Application\chrome.exe
python -m unittest test_ui_refresh -v
```

Set `AUTOTEST_BROWSER` to your installed Chromium/Chrome executable. The smoke test
uses local deterministic responses and checks desktop/tablet/mobile widths (1440,
768, 320 px), navigation, reduced motion, focus, request results and report filters;
it also checks long saved reports, expandable evidence, anchor navigation and mobile width. It does not send requests to real target websites. Without that variable, only the
static tests run. The existing integration tests remain available separately.

## Automatic model status, terminals, retest and history analytics

- The toolbar checks the configured OpenAI-compatible model with a small completion automatically when opened and after settings are saved. While the tab is visible and no test is running, it refreshes the cached result after about one minute. Disabled, connected, timeout, authentication and rate-limit states are distinct. The health probe uses up to 32 output tokens; use a local endpoint if you want to avoid external usage. Probe prompts and replies are not added to the logs.
- Open **Logs** for the upper combined terminal and lower independent LLM and Playwright consoles. Split, LLM, Playwright, Replay and Errors switch the lower pane; the global stream remains visible. Session selection, pause, search, and follow-newest work across all panes.
- In **Reports & replay**, select a run or failed case, review the exact saved ordered steps, supply any redacted text/URL values and authorize interactions. Retest creates a new run, retains its baseline and reports fixed, regressed and missing cases. Earlier actions are repeated to restore state. Older manual-only recordings still require reviewed steps, not automatic blind replay.
- **Developer report → History analytics** supports comparing 2–8 saved runs of the same recorded URL against a chosen baseline. View pass rates, API/image errors where recorded, elapsed time, case changes and sampled data differences; export CSV/JSON or print. Matching uses recorded action/selector/assertion/occurrence, not a claim that redacted inputs were identical.
- **Analyse with AI** is optional and sends aggregate counts and matched case IDs/verdict changes to the configured model, not raw screenshots, selectors, URLs, credentials, reasons or logs. Deterministic comparison remains available without AI. AI commentary is not a new verdict.

Run deterministic tests without a browser:

```bat
python -m unittest test_history_upgrade test_ui_refresh -v
```

## Components

| File | Purpose |
|---|---|
| app.py | API and application entry point |
| index.html | Test workspace and guided assistant |
| studio_ui.css | Responsive local design system |
| studio_ui.js | Shared navigation, connection status, and guided testing |
| manual.py | Manual recording |
| evidence.py | Evidence capture |
| dependency.py | Component dependency analysis |
| report.py | Reporting |
| requirements.txt | Python dependencies |

## Existing implementation notes and limitations

Run RUN_WINDOWS.cmd and open http://127.0.0.1:3030. Use only authorized test environments. Explicit interaction checkbox permits real website actions; even tab/search controls can have side effects. Automatic planning is restricted to discovered role=tab and input[type=search] controls plus visibility checks. State discovery is bounded and not exhaustive; positional selectors may become stale. Manual mode opens a headed browser and records click/change events, redacts values, captures best-effort after screenshots only. Stop via dashboard. Manual replay is deliberately blocked. Automatic replay uses saved ordered steps and compares aligned verdicts; reauthorize interactions. Replay last run is available in current dashboard session. Reports and saved workflow may contain confidential data including explicit test values, screenshots and API data. Keep local; enable vision only with permission to transmit screenshots to configured gateway. Vision requires compatible chat-completions model; failures are reported. Theme extracts computed text/accent/font and candidate logo; custom fonts/icons not bundled. Print using browser. API association is temporal, not proof of causality. No full browser or gateway verification performed. Run python -m pytest -q after installing pytest for five smoke/unit checks.

## CSS Selector Studio
Enter a website URL and click Auto-detect elements. Choose a discovered element or enter a CSS selector manually. Validate selector reports total and visible matches in a fresh browser session. Select action, input/key, expected output selector and optional expected text, then Add to workflow. Clear the default workflow if not needed. Authorize interactions before Start test. Discovery is limited to 300 visible top-document elements; authenticated sessions, frames and shadow roots are not shared with execution. Playwright is used for discovery and execution; Selenium is not required. Manual recording still lacks exact before-action capture. LLM text review now rejects common reasoning markers and overlong output, but is not a complete semantic validator.

## Recorder and picker update
Visual picker opens a separate headed browser for one selection (120-second timeout). Manual click recording intercepts trusted clicks and captures before invoking DOM click; this can alter site behavior and is not suitable for controls requiring trusted gestures. Input before evidence is a best-effort focus baseline, not exact keystroke capture. Manual cases group adjacent events heuristically; verdict OBSERVED is not a functional pass. API association is temporal, not causal. No manual replay. Screenshots can contain sensitive data. Live browser verification is required.

Unified reporting patch: missing image paths no longer crash vision review; case reports contain ordered steps, paired evidence, bounded API samples and a summary. Manual captures prefer semantic parent containers; exact CSS selection is preserved in selector mode. Automatic discovery is ordered vertically, but autonomous action coverage remains bounded and manual outcomes remain OBSERVED unless asserted. Vision requires an image-capable OpenAI-compatible model. Live browser and gateway testing required. Full-screen highlighted capture and complete workflow grouping are not implemented in this patch.

## Reporting upgrade
Optional highlighted full-page captures, independent OpenAI-compatible vision endpoint/model/key, per-case image captions, and basic input/submit grouping. Automatic discovery is bounded to 100 elements per state; interaction planning remains restricted to supported read-only actions. Manual grouping is heuristic. Browser and live model integration require local verification. API correlation is not proof of causality. PDF uses browser printing.

## Studio update
Four dashboard views: test workspace, LLM playground, live activity, reports and replay. Chat uses OpenAI-compatible chat completions. Logs include bounded model messages and omit image payloads; logs may still contain sensitive site data. Use only approved endpoints. Selector mode automatically plans supported interactions within selected regions when authorized. Manual mode records actions; manual records can be loaded for review with fresh inputs. Regression compares action/selector occurrences and verdicts, not complete visual or API diffs. Model planning remains limited to tabs and search fields. Live Windows, external model and PDF appearance not verified. Existing reports can be copied into reports/ for history, if they contain result.json. 

## Component dependency upgrade
Select one or more CSS containers, authorize safe interactions, and start selector testing. The engine discovers descendant controls and exercises bounded Previous/Next buttons, tabs/options and search inputs (sample value `test`). It preserves the selected container for screenshots and records changed DOM regions outside it. Changes are temporal observations, not proof of causality or correctness; automatic observation cases are inconclusive unless independently asserted. Arbitrary cards, canvas chart values, and generic custom widgets may require explicit workflow overrides. Replay retains the original action sequence and compares observed state differences; dynamic data can change normally. No pixel-level regression is claimed. Only use on authorized sites/test accounts. Model and browser settings remain in the existing dashboard.

## API Scout

See [API_SCOUT.md](API_SCOUT.md) for Studio integration, CLI, health reports, Postman export and offline installation.

## Browser inspection and REST testing

Open [REST client](http://127.0.0.1:3030/client) from local Studio. No extension installation or new production dependency is required.

1. Expand Captured traffic and choose an existing report, or enter an authorized page URL and a 1–30 second observation period. Capture page starts a new Playwright session. It cannot see your personal Chrome tabs. Page scripts can issue requests during loading.
2. Filter by case, URL or status. Select a request to fill the editor. Review the destination, enter missing query values, JSON headers and request body, and click Send. The client supports GET, HEAD, OPTIONS, POST, PUT, PATCH and DELETE. Writes require confirmation. Redirects are displayed without following them. The client respects the existing offline host policy.
3. The response shows HTTP status, time to headers, elapsed time, selected headers and a text preview capped at 512 KiB. Basic auth uses HTTPS or loopback. The browser's cookies are never forwarded. Use the Analytics & Postman link to export a collection and environment.
4. Favorites and the most recent 100 history entries use local browser storage. Templates keep method, origin, path, query names and header names. Paths can contain sensitive data. Review them before sharing. Request bodies, query values and header values are excluded. The last ten response previews remain in memory in this tab until cleared or reloaded. JSON favorites import and export work offline. Studio reports have their own retention and can include sensitive page data.
5. Choose Auto-detect elements → Angular & performance. Select a component or directive to inspect its DOM selector and relationships. When Angular exposes development APIs the explorer shows component names, field names, directives, events and injector type. It never edits application state. Production apps may only expose the version or ordinary DOM. The performance view shows browser paints and up to 100 observed long tasks at inspection time. It does not measure Angular change detection cycles.

### Feature references and boundaries

- [Angular DevTools](https://angular.dev/tools/devtools) informed the component view. Framework state editing, full injector graph, router tree and change detection profiling remain native DevTools features.
- [Postman Interceptor](https://learning.postman.com/docs/use/capturing-request-data/interceptor/) informed capture sessions and filtering. AutoTest exchanges files with Postman. No native bridge, cookie sync or restricted browser header replay.
- [API Tester](https://chromewebstore.google.com/detail/gjpgfhjgdajmdhialdclpkjmfkhbdchl) informed the request editor, history, favorites, response highlighting and dark mode. Local templates replace cloud sync. The client uses a fixed method list.

Keep Studio bound to loopback. Only send requests to systems you are authorized to test. Never expose the local REST client through a public tunnel.

## QA dashboard and acceptance

[Product plan and scoring rubric](PRODUCT_PLAN.md) · [Verification record](VERIFICATION.md)

Start Studio and open [Overview](http://127.0.0.1:3030/dashboard). The existing workspace stays at [/](http://127.0.0.1:3030/). Choose a saved run to review outcomes, case details, HTTP traffic and available artifacts. A completed job can contain failures. Pass rate uses passed plus failed cases as the denominator. Review skipped and inconclusive items separately. Older runs may lack newer exports. Run a fresh test to collect them.

To verify from the repository root, install the locked Python dependencies in an isolated environment, install Playwright Chromium or set AUTOTEST_BROWSER to a Chromium executable, and stage Newman on PATH. Run python verify_release.py (Windows with .venv can run VERIFY_WINDOWS.cmd). The verification command uses local fixtures, expects three deliberate negative controls and exits unsuccessfully if any pytest check skips or if the expected Newman outcomes change. It does not submit requests to live NSE endpoints. Use the offline instructions in API_SCOUT.md to prepare a matching Windows bundle before crossing an air gap.

## Developer report

Open [Developer report](http://127.0.0.1:3030/dashboard) and select a run. The report now brings the API timeline, case drill-down, data comparison, execution evidence, graph, logs and Postman exports into one workspace. [Request capture, variable handling and retest instructions](API_SCOUT.md#one-report-per-run). Run a new test to collect templates. Use test_templates.py with Chromium and Newman on PATH to verify the local POST round-trip.

## Guided testing on Windows

From a checkout with Python 3.12 and the virtual environment active, run these commands in CMD.

```cmd
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app:app --host 127.0.0.1 --port 3030
```

1. Open [Settings](http://127.0.0.1:3030/?tab=settings). Save a trusted OpenAI-compatible base URL and model. Check LLM sends one chat request with a 15-second timeout. The indicator shows the last probe in this tab for five minutes. A failed probe may indicate a wrong model or authentication error even when the host is up. Each browser origin has its own settings. The API key uses session storage, accessible to scripts on the same origin. Keep the app local and use a limited test credential. To disable model calls, clear the endpoint and save.
2. Open [Start testing](http://127.0.0.1:3030/?tab=start). Supply a URL, then enter a goal such as "Check the search field and the language switcher" or leave the goal blank for all detected cases. The goal filters discovered cases using model-selected IDs. The model cannot insert custom actions. A new goal replaces the previous selection. The browser renders the target during discovery. Use an authorized test environment.
3. Review selectors and actions. Search sends Enter. Optional plain text checks fill blank editable fields and compare their value immediately. Typing can trigger autosave. Use synthetic data. No automatic form submission is added to plain text checks. An observed change alone does not establish business correctness.
4. Review [Reports](http://127.0.0.1:3030/dashboard) → Cases. Each new run records available element metadata, steps and image pairs. Link outcomes use destination images. Missing images remain identified. Screenshots and logs can contain page data. Limit report access and retain only what you need.

Discovery samples up to 300 visible candidates from the main document per scan. Hidden menus, deep navigation, frames, shadow roots and lazy content may require separate tests. The scan does not establish complete site coverage. The status bar is part of the live application and is omitted inside embedded panels and portable reports.

The package now reads requirements.txt for dependencies. Keep the source checkout for the dashboard HTML and app.py. For local QA with Chromium set AUTOTEST_BROWSER to its executable and run python -m pytest -q test_studio_ui.py with pytest installed. The test uses a local simulated chat service.

[Full report, image diagnostics and verification](REPORT_QA.md)
