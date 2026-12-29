# TEST-11 Playwright

**Status:** `INTEGRATED` in Phase 2B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2b/record.json`, criterion P2B-AC06.

| | |
|---|---|
| Upstream | [Playwright](https://github.com/microsoft/playwright), browser and end-to-end testing |
| Pin | npm `@playwright/test` 1.66.1, commit `4222ebe7f99e30789ee65f29b14ac9f29f7ff9bd` (tag `v1.66.1`), three packages with integrity hashes in `runtime/package-lock.json` |
| Browser | Chrome Headless Shell 161.0.8219.4 for Linux x86-64, Playwright's Chromium revision 1260, by the SHA-512 of the official archive |
| License | Apache-2.0, "Portions Copyright (c) Microsoft Corporation". The browser: BSD-3-Clause and others, The Chromium Authors; its license file is in the archive |
| Cost | Free. No account |
| Platform | Upstream: Windows, macOS and Linux, with Chromium, Firefox and WebKit. Tested: Linux x86-64 with this Chromium build only |
| Network | None during a run: application and browser share a loopback interface without any other network. Fetching contacts `registry.npmjs.org` and `storage.googleapis.com` |
| Observed | 2026-12-28 |

## What is integrated

- **The packages**, installed in the cache with `npm ci --ignore-scripts`. None of the installed ones has an install script; the optional macOS package `fsevents` is left out.
- **The browser**, unpacked by `upstreams.py`, not by `playwright install`. Playwright's own downloader checks no hash, so the archive is checked against a SHA-512 here. Its MD5 equalled the one Google's storage publishes.
- **The adapter** `live_validation.py browser`: runs the project's own `playwright.config` with `--forbid-only`, no retries and one worker, and judges Playwright's JSON report.
- **`scripts/playwright_capture.cjs`**, a small Playwright reporter. The JSON report does not say whether a test opened a page; this does, so a test without a browser is not counted as a browser test.

## Findings

- Playwright exits 0 when a test is skipped. The adapter fails the run unless the profile excludes that test with a reason.
- A browser that does not start makes every test fail with exit 1, like a defect in the page. The adapter reports `BLOCKED` instead, because it says nothing about the page.
- `error-context.md`, written for each failed test, is phrased as a prompt for a coding agent. The report keeps only the error and the page's state.

## Limits

- One browser build. Nothing here supports a claim about Firefox, WebKit, Google Chrome or Edge; a profile that names another browser is `BLOCKED`.
- The application must be started by `webServer` in `playwright.config`, on the port in `PORT`, and need only Node.js and what is in the project.
- Of the browser's files, three are hashed at each verification. The archive was hashed whole when it was fetched.
