# Developer report verification · 22 December 2026

## Reproduce the detailed report

1. Open Start testing. Supply an approved URL. A goal normally narrows the selection. To keep every candidate, leave the goal empty or choose **Include all discovered cases** with the goal. Model matches carry a star. Failed model planning leaves the selection empty so you can review and select manually.
2. Use Select all, or filter by action, CSS class or text. Select only matches replaces the selection. Add matches expands it. Check the final count before authorizing. Discovery samples up to 300 visible candidates per page in the main document. The limit is 300 selected cases per run. Split larger sets by filter. Scan additional pages and states separately.
3. Review actions and test data. Plain text readback is optional. Use a test environment because links, clicks and inputs may trigger server actions. Only use non-sensitive examples.
4. Open Reports, select the saved run and choose **Full report · Print / PDF**. Print the full page to PDF. Each case uses a shared structure for steps, proof, API calls, expected versus actual outcomes and a model note or fallback. A navigation step has no prior target. A link can use the destination as after evidence. Unavailable captures stay explicit.
5. Use Images to filter failures by URL, case, format or error. Download images.json for details. For a rerun, replay the associated case or repeat the original sequence if it depends on earlier actions.

## How to interpret the numbers

The reference selector run has seven cases. Navigation, two destinations and one visibility check passed. Three clicks were inconclusive. The score among decided cases was 4/4. Only 4/7 of all recorded cases passed and five interaction attempts were made. A visibility result only checks visibility. An unasserted disclosure button can now demonstrate a change in aria-expanded. This does not validate panel contents. Use a precise output selector and condition for stronger checks.

The image audit observes browser traffic, including images on linked pages. It handles transport failures separately from HTTP errors and content types. The DOM check samples natural dimensions of HTTP(S) image elements and records new or changed states. A corrupt file can transfer successfully and fail the DOM check. An image error and a DOM failure can describe the same resource. These counts are separate from REST calls, Postman exports and case pass rates. Image evidence is attributed to the case active when a request began or the DOM observation occurred. Timing alone does not establish causality.

No automatic retries, protocol downgrades or extra downloads. A browser HTTP/2 error cannot identify the responsible host or intermediary. Compare a fresh approved replay with the browser network panel and server logs. Unloaded lazy resources, CSS backgrounds without an image element and images outside the sampled document may lack DOM verification.

## Run storage

Under reports/<run-id>/ the application stores result.json for case outcomes, plan.json for replay actions, events.json for logs, structure.json and graph.json for the page model, connections.json for linked controls, api.json for captured calls and images.json for asset checks. Image files remain alongside the HTML. The Postman bundle is scout/postman.zip. The PDF is a snapshot. Keep the run folder for working links, evidence and replay. Re-enter redacted inputs. Restrict access to report data and screenshots.

The backend indicator polls /health every 15 seconds. The model indicator shows the last manual chat probe for five minutes within that browser tab. The application avoids automatic paid model requests. Existing exported files are unchanged. Browser controls are excluded from print.

## Verification sources

- [Playwright request lifecycle](https://playwright.dev/python/docs/api/class-request)
- [Image intrinsic width](https://developer.mozilla.org/en-US/docs/Web/API/HTMLImageElement/naturalWidth)
- [Image loading completion](https://developer.mozilla.org/en-US/docs/Web/API/HTMLImageElement/complete)

## Local results

55 pytest tests passed with two dependency warnings. The separate Chromium replay script exited successfully. The fixtures exercised a valid PNG, a JPG 404, a corrupt WebP returned as HTTP 200, a simulated HTTP/2 transport error, CSS class filtering, adding text fields, model selection with full coverage enabled, a verified disclosure change and an inconclusive click. A separate local run recorded navigation plus 12 button checks, 12 screenshot pairs and 13 expected-versus-actual sections across 24 PDF pages. Backend and model indicators were present on the execution, analysis, graph, API and waterfall pages. The model was unchecked during the larger run. Live NSE, live model quality and Windows behavior remain unverified.

## Image previews · 23 December 2026

Open Reports → Images or API analytics → Image endpoints & previews. The dashboard groups by recorded URL, with 40 groups per page. Query values are removed, so one group can represent multiple requests or different files. Expand Check history for individual results. The full printable report includes local thumbnails and labels broken-image location screenshots separately.

For new runs, the browser captures eligible image response bodies and renders WebP thumbnails in an isolated offline browser context. Viewing a report does not download the source images again. Thumbnails are stored in the run folder and can contain private data. The capture budget is 4 MiB per response, 500 unique previews, 24 MiB of preview files, up to 256 queued tasks and 50 visible broken-image crops per run. Unsupported, oversized, cached, failed or undecodable responses may have no thumbnail. Keep the original run folder with the HTML.

Retry image GET sends a new request using the displayed URL without cookies, credentials or the original query. The same network policy as the REST client applies. Check authorization and the endpoint before using it. This can produce a different result from the original browser session. It leaves the original evidence unchanged. REST image responses up to 512 KiB can be displayed inline. Use a new capture to populate older reports.

Validation with a local copy of a 5,151-row export identified 2,843 failed checks for 51 distinct recorded URLs. Filtering and opening one 91-entry history generated zero external requests. Browser fixtures include a valid image, a missing resource and invalid image bytes.
