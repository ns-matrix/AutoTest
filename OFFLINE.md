# AutoTest Studio • offline operating guide

## Prepare once

1. On a connected Windows staging machine with the same Python version and architecture as the offline workstation, run PREPARE_OFFLINE.cmd in a fresh checkout. Use Python 3.12 x64 where available. Archive the resulting wheelhouse with the source. Review packages and verify the transfer using your organization's approved process.
2. Supply installed Chrome or Edge separately. Use an approved local OpenAI-compatible chat endpoint or clear the LLM base URL to run deterministic checks only. No hosted model is required.
3. On the isolated workstation, allow only approved internal hostnames, including required assets and model hosts. In Command Prompt run the following, substituting your own hosts.

```bat
set "AUTOTEST_HOSTS=qa.internal,model.internal"
RUN_OFFLINE.cmd
```

Open http://127.0.0.1:3030. Loopback is included by default. Local model example is http://127.0.0.1:31415/v1. Use the endpoint verification button before testing. Do not use the normal online launcher for offline installs.

The offline flag enables hostname checks on initial URLs, model calls and routed browser traffic, blocks service workers and filters WebSockets. Treat the operating system firewall and physical network boundary as authoritative. Browser redirects, DNS, browser background activity and model infrastructure require independent isolation. Avoid live production writes. Use synthetic test data and protect reports as sensitive. Screenshots, DOM text, API samples, selectors, model prompts, responses and errors may expose data. A fresh fill value is omitted from the saved action, but visible page content may still reveal it.

## Run and retest

1. Enter a URL. Select whole website for discovery or selector testing for an explicit workflow. Automatic planning requires its checkbox. Interactions require separate authorization. Without a model, discovery can fall back to visibility checks and authorized tab clicks.
2. In selector testing, choose a CSS selector, expand Advanced functional overrides and add actions. Include expected output selectors and text for functional verdicts. Actions without outcome assertions can remain inconclusive.
3. For clock verification, choose clock and enter a selector containing only the display text. Use %d/%m/%Y, %Y-%m-%d %H:%M:%S or %I:%M %p as appropriate. Choose 330 minutes for IST or leave blank for system time. The default tolerance is 60 seconds. Dates compare calendar days, minute displays compare at minute precision and time-only values use the nearest midnight. Unknown formats are inconclusive. Use a synchronized host clock. Market timestamps, holidays and publication dates may legitimately differ.
4. Optional first-page discovery checks up to 20 visible candidates with IDs matching time, role=timer or data-current-time and supported numeric formats. Enable only when these represent the current time. The LLM explains recorded measurements. Python determines the verdict.
5. Follow Live activity, then open Reports & replay. Select a saved run, review all steps, failed targets or a single target. Earlier actions execute once through the last requested target to restore browser state. This may repeat side effects. Review the preview, supply fresh fill values and enable Show Chromium to watch. The original plan is reused without fresh planning. Model assessment may run again. Replay starts a new browser session. Login state, query parameters and temporary tokens may require a new recording.
6. Manual recordings load through a selected group into the editable workspace. Supply fresh test values, review unsupported controls such as dropdowns and add expected outcomes before running. Legacy grouped reports support whole-plan replay only. Keep old reports local and review their contents before reuse.

## Output and interpretation

Each reports/<run-id>/ directory includes index.html (printable), result.json (cases, comparison, timings and counts), events.json (timeline), plan.json (ordered actions), api.json and available screenshots. A failed viewport is captured when possible. Pass percentage uses passed / (passed + failed). Skipped, observed and inconclusive remain separate. All replay totals include prerequisite cases. Inspect target_results separately. A completed run can contain failures. Timing includes evidence capture and waits. Run duration also includes model review. Logs use timezone-aware wall time and durations use a monotonic timer.

For API replay POST /replay/{id}?scope=all, failed or TC-002 with the normal run configuration and optional inputs keyed by case ID. Example body follows.

```json
{"url":"http://127.0.0.1:8080","base_url":"","allow_interactions":true,"inputs":{"TC-002":"sample search"}}
```

Use GET /status/{id} until completion. Retrieval and playback use local files. Do not execute arbitrary model-generated Python. Only supported structured actions enter the runner.
