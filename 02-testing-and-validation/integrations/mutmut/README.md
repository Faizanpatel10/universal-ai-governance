# TEST-08 Mutmut

**Status:** `INTEGRATED` in Phase 2A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2a/record.json`, criterion P2A-AC07.

| | |
|---|---|
| Upstream | [Mutmut](https://github.com/boxed/mutmut), mutation testing for Python with pytest |
| Pin | PyPI `mutmut` 3.10.0, tag `3.10.0`, commit `b533ee208f1c6e84e39f240e41c4d0d6b02ba002`; the installed files that are pinned equal that commit's |
| License | BSD-3-Clause, "Copyright (c) 2016, Anders Hovmöller" |
| Cost | Free. No account |
| Platform | Upstream: Python 3.10 or later on Linux and macOS, and Windows since 3.9.0. Tested: CPython 3.14 on Linux x86-64, the only platform the wheels in `runtime/requirements.lock` are for |
| Network | None. No network service was found in its source, and it runs here without network. Fetching contacts PyPI |
| Observed | 2026-12-28 |

## What is integrated

- **The tool**, from 21 hash-locked wheels in a virtual environment in the cache. The lock includes Hypothesis, so that property tests can be the suite under mutation.
- **The adapter** `test_integrity.py mutate`: `mutmut run`, then the per-mutant exit codes from Mutmut's `.meta` files, its own totals from `export-cicd-stats`, and `mutmut show` for every mutant that was not killed. If the totals and the exit codes disagree, the run fails.

Which files are mutated is the project's own `[tool.mutmut]` configuration; the policy's `files` lists those that must be.

## Findings

- `mutmut run` exits 0 when mutants survive. The adapter exits 1.
- Mutmut counts pytest's exit code 3, an internal error, as killed. Here it is inconclusive, because no assertion failed.
- Code marked `# pragma: no mutate` does not appear in Mutmut's results at all. The adapter looks for the comment and fails the run.
- The sample's weak suite passes, but its assertions compare the code with itself. Mutmut shows that a share could be two cents too high or one too low without any test failing.

## Limits

Mutmut mutates code inside functions, not module-level statements. Its result files are read as version 3.10.0 writes them.
