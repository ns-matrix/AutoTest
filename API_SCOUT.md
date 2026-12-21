# API Scout for AutoTest

Only scan systems you own or are authorized to test.

Use Python 3.12 (the host application uses 3.12 syntax). In the activated AutoTest virtual environment run

    python -m pip install -r requirements.lock
    python -m pip install --no-build-isolation .
    python -m playwright install chromium
    python -m uvicorn app:app --host 127.0.0.1 --port 3030

Open API testing & Postman export in Studio, run a page test and open Developer report → API analytics. Studio analyzes existing traffic without sending extra requests. Normal AutoTest workflows have their own settings and are outside the Scout CLI network policy. The standalone CLI has no LLM dependency.

## CLI and local demo

    python examples/mock.py

In another terminal in the same environment

    apiscout scan http://127.0.0.1:8099 --runs 2 --window 3 --out demo --offline-check
    apiscout offline-check --out demo
    apiscout import-har examples/demo.har --out imported
    apiscout report imported
    apiscout scan https://example.invalid --spec local-openapi.yaml --spec-only --out contract
    apiscout scan http://127.0.0.1:8099 --baseline demo/report.json --out comparison --config config.yaml

Open report.html directly. Keep its directory for CSV, Markdown, JSON and Postman downloads. Use new directories to avoid mixing scans. Report regeneration reads report.json. Import postman/collection.json and postman/environment.json, select the environment and restore necessary variables and headers. Captured authorization headers contain placeholders only. Uncaptured authorization is disabled by default. Review each request before sending, especially writes. The collection is validated locally with the official Postman v2.1 draft-07 schema from https://schema.postman.com/collection/json/v2.1.0/draft-07/collection.json .

## Scope and measurements

One page, one scroll, exact HTTP(S) origin including scheme and port. No crawling, hidden route probing, JS mining, GraphQL introspection or automated login. Choose the final URL directly. Redirects, WebSockets, service workers and non-read methods are blocked in the standalone scan. Page initialization can still issue GET requests. Use controlled test systems. Browser interception can affect timing and streaming. The CLI samples only observed fetch/XHR GET, HEAD and OPTIONS, serially up to five requests per second by default. The rate applies to resampling, not native page load. Five extra samples per normalized method/path by default. Use --runs 0 to disable extra calls. Retry delays over 60 seconds stop sampling. Browser captures and additional samples both contribute to status counts. The sanitized HAR uses zero as an unavailable duration and excludes bodies and headers. HAR import processes supplied HTTP entries including static assets. Local spec paths are documentation only and are never requested.

For authenticated HTTP resampling use --auth-file examples/auth.yaml with SCOUT_TOKEN set outside the repository. Exact origin required. Supported types are bearer, api-key (X-API-Key), and basic (username:password in the environment variable). Browser discovery is anonymous. No stored credentials or auth in generated collections. Sensitive values could still occur in path names, query keys or field names. Inspect artifacts before sharing.

Nearest-rank percentiles, population standard deviation and HTTP 2xx or 304 success. All 401/403 is auth-required. A mix of successes and failures or p95 above slow_ms is degraded. Healthy earns 100, degraded 50 and failing 0. Other states are excluded. The mean is the score. HTTP Date difference includes network delay and cache effects. TTFB approximates time to response headers. Bodies over 1 MiB are sampled only up to the next chunk. Schema comparison covers top-level keys and types. Findings are review hints. This is not exhaustive service coverage.

## Air-gap preparation

On a connected staging machine matching the target OS, architecture and Python version, in a clean virtual environment use make bundle on Linux. On Windows PowerShell use

    python -m pip download --only-binary=:all: -r requirements.lock -d vendor/wheels
    python -m pip install -r requirements.lock
    python -m pip wheel --no-deps --no-build-isolation -w vendor/wheels .
    $env:PLAYWRIGHT_BROWSERS_PATH="$PWD\vendor\browsers"
    python -m playwright install chromium

Transfer the repository including vendor. Run sh install_offline.sh or .\install_offline.ps1 and activate .venv. Set PLAYWRIGHT_BROWSERS_PATH to the absolute vendor/browsers directory in each new shell. Provision system Chromium libraries separately. For a missing browser set AUTOTEST_BROWSER to a compatible installed Chromium executable. Use import-har or --spec-only if browser launch is unavailable. For TLS errors install the internal CA in the appropriate trust stores. Do not disable certificate checks.

Use an external default-deny firewall allowing only the target for actual isolation. The offline check reads network.json and fails on blocked attempts or navigation errors. It is a routing diagnostic, not proof of zero OS or browser background traffic. Browserless modes do not generate that file. Keep the database-free output directory private.

## Find errors and replay one test case in Postman

Open Case APIs & Postman from an execution report. A case identifies the action active when a request started. Background requests can be included. Use Reset for the full run. Failures only includes HTTP 400 and higher (including 401/403) and transport failures, even on otherwise successful endpoints. Filters select endpoint rows, so the HTTP code filter retains the other responses for that endpoint. Case selection recalculates row counts, status and percentiles using that case alone. Categories use the first non-version resource path segment.

Copy tests copies the post-response JavaScript. Copy request copies an importable single-request collection. Download filtered collection retains separate captured requests for matching cases and HTTP outcomes. Endpoints without captured templates use a generic request. Import it and the accompanying environment in Postman. Supply path/query variables, request bodies and authentication locally. Click Send for an individual reviewed request. These templates do not recreate the browser session. No write is retried by the report.

The total number of website operations is unknown without a complete contract. Use the scan command with --spec openapi.yaml at the same origin and base path. Coverage is observed documented operations divided by all documented operations in that file. Undocumented traffic does not raise this percentage. Dynamic IDs and query variants can collapse into one operation. GraphQL operations sharing a URL are not counted separately.

For load verification compare the same flow and cache state in browser DevTools Network with the Studio request log. Navigation Timing measures first byte, DOM ready and load event from navigation start. Playwright request timing uses responseStart and responseEnd when available, falling back to runner elapsed time. Browser routing affects CLI latency. HTTPX samples exclude browser rendering. Timed sample counts indicate data completeness, not accuracy. Inspect individual samples for HTTP status, source timing and clock differences. Use repeated runs and compare like-for-like conditions.

## Request timeline

Each waterfall row represents one time-stamped request. The horizontal axis shows elapsed time from the earliest matching request. Rows are ordered by UTC start time. Select a bar for start, end, duration and first-byte timing. Very fast requests get a minimum-width marker. For longer requests the lighter segment represents time to first byte when measured. Dashed markers indicate missing durations. Untimestamped requests remain in the endpoint table. Filters update the chart. Use Reset to restore the full time window.

## One report per run

Start at /dashboard and choose a saved run. Move between Overview, Cases, API analytics, Postman & retest, Data comparison, Steps & proof, DOM graph, Logs and Evidence. These sections stay in the same browser tab. API analytics shows failures and slow requests first (up to 25), followed by the complete interactive report. Choose Inspect request to locate a specific API ID. Case IDs indicate request-start context, not proof of causality.

Under Postman & retest, filter by test case, API ID or resource. Expand a row to see the actual exported request definition. Copy tests or choose Edit & test to open that specific capture in the REST client. Credentials, bodies and query values are not stored in REST favorites. New capture templates are stored with reports, so set an appropriate retention period and restrict access.

Download Postman bundle (scout/postman.zip), extract both files and import collection.json and environment.json into Postman. Select the imported environment, check baseUrl, latencyMs and path variables and fill the variables marked in each request description. Inspect JSON types after replacing placeholders. Review writes individually. Never run a whole collection against production without reviewing side effects. The local editor blocks unresolved placeholders. External Postman runners do not apply Studio's confirmation dialog.

New browser captures retain the content type, selected Accept values, query keys, JSON structure and URL-encoded form pairs. Short, constrained fields such as page, limit, sort, exchange and uppercase symbol may be retained. Unknown scalar values, credentials and custom X-header values become variables. Cookies are not exported. Re-establish authenticated sessions locally. File uploads, unsupported bodies and payloads over 64 KiB need manual input. Dynamic IDs can be normalized. Redaction cannot classify every business-sensitive path, schema name or value. Use approved fixture data. Older captures cannot recover fields that were never saved.

The legacy postman_collection.json remains for older tooling. Use the new bundle for request variants and populated fields. HTTP success and latency assertions are defaults. Adjust them for business-specific and expected negative scenarios.
