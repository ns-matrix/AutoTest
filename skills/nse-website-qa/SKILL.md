---
name: nse-website-qa
description: Use AutoTest Studio to inspect NSE India web pages, map rendered controls and CSS classes, verify market widgets, and compare evidence across authorized runs.
---

# NSE India website QA

Use the repository's AutoTest Studio with the NSE India profile. The entry point is https://www.nseindia.in/. The other supported hosts are nseindia.in, www.nseindia.com and nseindia.com over HTTPS. Inspect only authorized public pages. Do not sign in, submit orders, bypass access restrictions or exercise other transactional controls.

1. Start Studio according to SETUP_AND_TESTING.txt. Set the Chrome executable and clear the model endpoint for deterministic-only testing when needed.
2. Expand **NSE India · Website QA**. Scan the homepage or paste a specific NSE page and scan the entered URL. Wait for the rendered selector dictionary. A challenge page, blocked response or missing group is a coverage gap. Stop if the website denies access.
3. Download nse-selectors.json. Each entry includes a CSS selector, tag, ID, class list, parent, test group and check type. Review positional selectors after layout changes. Use Auto-detect elements for the separate Beautiful Soup relationship map.
4. Review the defaults. Add the desired interaction checks explicitly, load the queue, verify test input and authorize interactions only when approved. Start the run. Limit the plan to 100 cases. Rescan each page separately.
5. Inspect index.html for actions, proof images, API observations and test results. Inspect analysis.html for sampled records and timestamps. Use Reports & replay for an existing baseline. Re-enter search text on replay. Scan again if a control or URL has changed.

## Interpret the evidence

- Market breadth checks whether advances, declines and unchanged sum to the displayed traded count. Investigate mismatches during streaming updates with a second sample.
- Turnover checks for a rendered row with a numeric volume. Quotes check for a displayed NIFTY 50 price. Neither confirms exchange data accuracy.
- Published IST timestamps measure drift from the system clock. Historical and closed-market data can legitimately differ. Freshness needs an explicit requirement.
- Search verifies input retention and an associated output's visibility if declared. Verify a particular result using an explicit text assertion.
- Carousel checks observe movement or active state. Autoplay can affect these results. Period tabs with an associated panel check its visibility. Other period controls are visibility-only.
- Selected same-origin public links use the destination and return workflow. Other controls remain visibility-only until a reviewed action and expected outcome are provided.
- Treat unrecognized values as inconclusive. Record missing features separately. Never infer that an untested control passed.
