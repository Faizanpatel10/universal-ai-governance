# TEST-10 Hypothesis

**Status:** `INTEGRATED` in Phase 2A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2a/record.json`, criterion P2A-AC09.

| | |
|---|---|
| Upstream | [Hypothesis](https://github.com/HypothesisWorks/hypothesis), property-based testing for Python |
| Pin | PyPI `hypothesis` 6.179.0, tag `v6.179.0`, commit `fc3219318476d7782c13184865b0cbaedc9274fc`; the installed files that are pinned equal that commit's |
| License | MPL-2.0, "Copyright (c) 2013, David R. MacIver". Some files come from other projects under their own licenses, as its LICENSE.txt says. Using it unmodified places no condition on the project's code; changed Hypothesis files would have to stay under the MPL |
| Cost | Free. No account |
| Platform | Upstream: Python 3.11 or later. Tested: CPython 3.14 on Linux x86-64, the only platform the wheels in `runtime/requirements.lock` are for |
| Network | None by default. Its `GitHubArtifactDatabase` downloads examples from GitHub only if a project configures it; the adapter runs without an example database. Fetching contacts PyPI |
| Observed | 2026-12-28 |

## What is integrated

- **The library with pytest**, from 7 hash-locked wheels in a virtual environment in the cache.
- **The adapter** `test_integrity.py properties`: runs only the property tests, with a fixed seed and no example database. `scripts/hypothesis_capture.py` receives each generated example through Hypothesis's own observability setting, so the report says how many examples really ran, not how many were configured.
- **Judgement:** a failing property gives FAIL with the smallest failing example; fewer examples than `min_examples` gives INCONCLUSIVE; a required property that did not run gives FAIL.

## Reproducing a failure

The same `--seed` gives the same result. The report also holds the `@reproduce_failure(...)` decorator that Hypothesis prints. Added above the test, it replays that one example; on corrected code Hypothesis then answers `DidNotReproduce`.

## Writing properties that mean something

Take the property from the requirement ("the shares add up to exactly the bill"), not from the code. `assert f(x) == f(x)` passes for any code. Hypothesis cannot notice that; mutation testing with [Mutmut](../mutmut/README.md) can, and the sample's weak suite shows it.

## Limits

A property over very few possible values may need a lower `min_examples`, which applies to the whole project. A project that loads its own settings profile during a test hides the examples from the report, which then fails.
