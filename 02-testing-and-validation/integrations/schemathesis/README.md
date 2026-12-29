# TEST-13 Schemathesis

**Status:** `INTEGRATED` in Phase 2B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2b/record.json`, criterion P2B-AC08.

| | |
|---|---|
| Upstream | [Schemathesis](https://github.com/schemathesis/schemathesis), API tests generated from an API description |
| Pin | PyPI `schemathesis` 4.36.5, commit `f4fa60971962d6e25fb2e7d90812718e2cd1e582` (tag `v4.36.5`), with every dependency by SHA-256 in `runtime/requirements.lock` |
| License | MIT, "Copyright (c) 2020-2026 Dmitry Dygalo & Schemathesis.io" |
| Cost | Free. No account. Schemathesis.io is a separate service and is not used |
| Platform | Upstream: Python 3.11 or later. Tested: Linux x86-64, CPython 3.14. The lock holds wheels for that platform only |
| Network | None during a run: application and tool share a loopback interface without any other network. Fetching contacts `pypi.org` and `files.pythonhosted.org` |
| Observed | 2026-12-28 |

## What is integrated

- **The packages**, wheels only, installed with `--require-hashes` in a virtual environment inside the cache.
- **`scripts/serve_and_run.py`**, which starts the application, waits until it answers, runs the tool in the same network namespace and stops the application.
- **The adapter** `live_validation.py api`: runs every check of Schemathesis with valid and invalid input and a fixed seed, without its example database. It judges the tool's JSON report together with every recorded request, answer and check.

## What counts

| Observed | Meaning |
|---|---|
| An invalid request is refused with a documented 4xx answer | Expected; counted as refused |
| A 5xx answer | `E_SERVER_ERROR`, a failure of the application |
| An undocumented status, an answer that violates its schema, accepted invalid input | `E_CONTRACT`, a violation of the description |
| An operation without a valid and an invalid request that was answered | `E_TESTS_NOT_RUN`; a valid description alone proves nothing |
| The application did not start, or ended during the run | `E_APP_NOT_STARTED`, `E_APP_DIED` |

Each failure is recorded with the shortest request that caused it, as a `curl` command for the address in `$URL`. A failure that depends on earlier requests needs the application in the same state.

## Findings

- With the same seed the sample's defects gave the same failures and requests. Another seed also found them, partly with other requests.
- When an approved exclusion removes every operation that others link to, Schemathesis stops with an error instead of skipping sequences of requests. Only then does the adapter repeat the run without them; an API without any links needs no such step.
- Schemathesis groups failures. A defect that several checks notice, such as a server error with an undocumented status, is listed once per check.

## Limits

- OpenAPI files in JSON only. YAML, GraphQL and authentication were not tried.
- A pass means that the generated requests found nothing, not that the API is correct. How many are generated is the profile's `max_examples`.
- Schemathesis does not judge whether a correct-looking value is right. In the sample, a wrong price in cents would pass.
