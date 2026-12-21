# AutoTest Studio validation · 21 December 2026

## Windows log review

The supplied session recorded 61 HTTP 200 replies, two 304 cache validations and one favicon 404, followed by orderly shutdown. A successful HTTP request for a report does not establish that its test cases passed. The new favicon route addresses the missing icon. The built Python wheel metadata includes both FastAPI and Uvicorn.

## Acceptance checks

| Check | Observed evidence | Result |
| --- | --- | --- |
| Save settings | Loopback chat fixture received expected authorization. API key absent from localStorage. | Pass |
| Status continuity | Connected badge on report, logs, client and start page in the same tab | Pass |
| Invalid model endpoint | A missing loopback endpoint showed HTTP 404 as Failed | Pass |
| Automatic discovery | Four candidates on a local page with a button, text input, textarea and link | Pass |
| Goal selection | Fixture chose one valid button and one invalid ID. Only the valid case was selected. | Pass |
| Interaction permission | Run blocked until authorization selected | Pass |
| Text entry | Both text controls offered fill. One executed and verified via readback. | Pass |
| Developer evidence | Selected button recorded #open and class cta, with paired images in the case view | Pass |
| Browser regression | Local selector checks, link destinations, search, replay, batch selection and Postman download | Pass |
| Responsive layout | No document overflow at 390 CSS pixels on Start, Settings, Report, Client and Logs | Pass |
| User's Windows installation after update | Requires local confirmation | Unverified |
| Real model relevance and NSE authenticated flows | No real credentials or live production actions used | Unverified |

## Release decision

Suitable for local evaluation. Before production use, validate the actual model against a reviewed list of goals, inspect screenshot redaction needs, compare discovered controls with a known inventory on each approved page and verify Windows startup from a clean checkout. Review every case marked observed, skipped or inconclusive. Do not count these as functional passes.

## Reproduction

With development tools installed, set AUTOTEST_BROWSER to a Chromium executable and AUTOTEST_OFFLINE to 1. Put Newman on PATH. Run python -m pytest -q followed by python test_selector_browser.py. The model adapter test uses localhost ports 3874 and 3875. The browser replay script uses port 3857.
