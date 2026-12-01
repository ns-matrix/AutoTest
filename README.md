# LLM Playwright Browser Flow Recorder V6

**Playwright only; Firefox engine.** No Chromium/Chrome executable is launched.


## What's new in V7
- Fixes custom gateway model-catalog errors: if a configured model such as `qwen2.5:3b` is rejected as unknown, the client retries once using `model: "auto"` as recommended by the gateway, then saves `auto` locally after a successful retry.
- Selecting the OpenAI-compatible provider defaults the model field to `auto` when switching from the Ollama default.
- The model setting accepts `auto` or an exact ID returned by the configured endpoint’s `/v1/models`.

## What's new in V6
- Select Ollama **or** any OpenAI-compatible chat-completions API from dashboard settings.
- Configure provider, base URL, model, API key, timeout and maximum response tokens without editing source.
- Your API key is stored locally in `llm-config.json`; this file is gitignored. Do not commit it or share it.
- API key can be omitted for local services; leave the key input blank to retain an already-saved key.
- JSON response mode is used when supported; the client falls back to a normal chat-completion request for endpoints that reject `response_format`.
- LLM timeout configurable to avoid a hanging request. Ollama requests keep the model warm for 10 minutes.
- User actions are reported separately from background network traffic, so API calls no longer appear as if the human clicked them. Reports narrate each human action with before/after screenshots and page-state evidence.
- The report includes a **Replay this task again** button. It reruns the saved test case in Firefox using the saved profile.
- Each replay compares its final URL, page title, visible page text and failed-action count against the previous replay, and lists only changed/new/removed items. The previous report is not sent wholesale to the LLM for comparison.


## Quick start (Windows PowerShell)
```powershell
npm install
npx playwright install firefox
Copy-Item .env.example .env
ollama pull qwen2.5:3b # optional; only if you choose Ollama
npm start
```
Open http://localhost:3030.


## Configure the LLM in the dashboard
Expand **LLM settings** and choose:
- **Ollama:** Base URL `http://127.0.0.1:11434`, model e.g. `qwen2.5:3b`.
- **Custom / OpenAI-compatible API:** Base URL e.g. `http://127.0.0.1:31415/v1`, model ID, and API key. If the gateway error says the model is not in its catalog and recommends automatic routing, set Model name to `auto`; this version also retries once with `auto` automatically when it detects that exact model-catalog error. The agent calls `/chat/completions`.

Set timeout (default 120 seconds) and max output tokens (default 1600). Save settings; changes apply to future LLM calls immediately without restarting the server.


## Provider/API support
- Ollama native `/api/chat`
- OpenAI-compatible `/chat/completions` endpoints
- The custom provider must expose Chat Completions and JSON output or accept normal chat completion after the JSON-mode fallback. Anthropic-native `/v1/messages` is not implemented in this version.


## Report behaviour
- The activity timeline contains only user interactions (clicks, typing/change events, keyboard actions, scrolling and navigation).
- Network requests are retained in a separate diagnostic section and are not counted as user actions. Request headers, bodies and entered field values remain excluded.
- Automatic replay runs after the first demonstration. Use **Replay this task again** in the HTML report for later runs.
- Differences are computed from the prior saved replay state; unchanged page text is omitted.

## Output
```text
reports/<run-id>/
  report.html
  generated-test-case.json
  session.json
  video-demo/
  video-replay/
  event-####-before.png
  event-####-after.png

tasks.json  # deduplicated registry; matching task runs are grouped
llm-config.json # local settings and API key; gitignored
```


## Security note
API credentials are stored locally in plain text in `llm-config.json`. Keep the file private and do not commit it. If you pasted a live API key into a chat or other shared surface, rotate it and use the replacement in dashboard settings.


## Known limitations
- Semantic replay can diverge from the demonstration; reports should be reviewed.
- Consequential actions (payments, purchases, sending, publishing, deleting and sensitive submissions) are blocked for manual approval.
- Runtime has not been integration-tested against every custom provider; syntax checks only are not proof of API compatibility.
"# AutoTest" 
