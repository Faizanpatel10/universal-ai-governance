# TEST-09 StrykerJS

**Status:** `INTEGRATED` in Phase 2A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2a/record.json`, criterion P2A-AC08.

| | |
|---|---|
| Upstream | [StrykerJS](https://github.com/stryker-mutator/stryker-js), mutation testing for JavaScript and TypeScript |
| Pin | npm `@stryker-mutator/core` and `@stryker-mutator/mocha-runner` 10.3.0, tag `v10.3.0`, commit `5e55519553f447357b271a80fb38133e25a99b27`; `mocha` 12.0.3 |
| License | Apache-2.0, package author Simon de Lang. The 214 locked packages declare permissive licenses, and one (`caniuse-lite`) CC-BY-4.0 |
| Cost | Free. No account |
| Platform | Upstream: Node.js 22 or later. Tested: Node.js 24 on Linux x86-64 |
| Network | None needed. Its dashboard reporter sends results to `dashboard.stryker-mutator.io` only when it is selected; the adapter selects the JSON and text reporters. Its worker processes need loopback. Fetching contacts `registry.npmjs.org` |
| Observed | 2026-12-28 |

## What is integrated

- **The tool**, from `runtime/package-lock.json` with `npm ci --ignore-scripts`. No locked package has an install script.
- **The Mocha runner**, with coverage per test. Mocha's JSON reporter gives the test results.
- **TypeScript** as Node.js 24 runs it, by removing the types. Syntax that needs compiling, such as `enum`, does not work, and types are not checked.
- **The adapter** `test_integrity.py mutate`: StrykerJS's JSON report, judged by the project's policy. StrykerJS exits 0 with survivors unless a threshold is set; the adapter exits 1.

## Findings

- **Timeouts.** StrykerJS counts a timeout as detected in its score. This adapter never does. In the sample two mutants, an empty loop body and `left += maxGrams`, make `parcelCount` never return for a weight above 0, so no assertion can see a wrong value. StrykerJS stops them after a number of loop passes ("Hit limit reached"), not by the clock, so the result does not depend on the machine. The report shows them as timeouts, not as killed, and they lower `detected_percent`. The profile records a review for each, and `verify_phase2a.py` confirms both without StrykerJS.
- **A timeout can hide a detection.** StrykerJS stops a mutant at its first failing test. `left <= 0` was first reported as a timeout, because the test with the empty shipment ran first. The next test catches it by assertion. With that test first, it is killed.
- npm's deprecation notice for `glob` contains a person's e-mail address. It was removed from the committed lock file; that text is not covered by any hash.

## Known advisories

`npm audit` on 2026-12-28 lists seven moderate findings: seven packages, of which three have an advisory themselves (seven advisories) and four only depend on them (`@stryker-mutator/core`, `@stryker-mutator/mocha-runner`, `mocha`, `typed-rest-client`).

| Package | Advisory | Problem | Applies here? |
|---|---|---|---|
| `minimatch` 10.2.6 | GHSA-g3hv-75wg-m249 | A crafted pattern can take very long | **Reachable.** StrykerJS and Mocha match file patterns with it. The patterns come from the project's own configuration |
| `minimatch` 10.2.6 | GHSA-c859-jr93-m5j4 | `escape()` output can match more or less than the text | No call of `escape()` found in StrykerJS or in Mocha's file lookup |
| `glob` 13.0.7 | GHSA-qxr8-q827-836c | `ignore` patterns lack a limit on brace expansion | **Reachable** through Mocha's file lookup, again with the project's own patterns |
| `qs` 6.15.1 | GHSA-q8mj-m7cp-5q26 | `stringify` crashes on comma-format arrays | Not reached, see below |
| `qs` 6.15.1 | GHSA-6pq8-jhm2-2vcw | `stringify` crashes on comma-format arrays with a crafted element | Not reached |
| `qs` 6.15.1 | GHSA-x5fp-wj9c-mxmx | `parse` can exceed its array limit | Not reached; its only user calls `stringify` |
| `qs` 6.15.1 | GHSA-4mjr-xmp4-gh2g | Crash through a crafted `isBuffer` | Not reached |

`qs` belongs to `typed-rest-client`, which StrykerJS uses for its dashboard reporter and for `stryker init`. The adapter selects neither and gives the tool no network.

**Remaining risk:** a project with a hostile file pattern could slow or hang its own mutation run. The adapter stops a run after 15 minutes and reports BLOCKED. Such a project already has its code executed by the run, so this gives it no new ability. Running StrykerJS outside the adapter has none of these limits. "Not reached" is from reading the installed code, not from a test.

**Why the versions are kept:** npm offers compatible updates for `glob` and `qs`, but for `minimatch` only a downgrade of StrykerJS to 6.4.1 and Mocha to 11.4.0. The locked tree is the one that was verified. Check again when StrykerJS or Mocha is upgraded.

**Lock file:** every version and integrity hash is as npm resolved it. Only the text of one deprecation notice was edited, see above.

## Limits

Jest, Vitest, Jasmine, Karma and the other runners StrykerJS supports are not integrated. A project with one of them is not supported yet.
