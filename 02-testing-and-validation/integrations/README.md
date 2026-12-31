# Testing and validation integrations

Two parts, selected independently in the `testing` section of a project's `uag-profile.json`:

- [Test integrity](#test-integrity-phase-2a) (Phase 2A), by language: would the tests notice wrong software?
- [Running applications](#running-applications-phase-2b) (Phase 2B), by what the project is: does the running software behave as required?

## Test integrity (Phase 2A)

Four tools that show whether a test suite would notice wrong software. A project selects only those that fit its language:

| Language | Mutation testing | Property-based testing | Test runner | Sample |
|---|---|---|---|---|
| `dotnet` (C#) | [Stryker.NET](stryker-net/README.md) | | `dotnet test` (vstest) | `examples/test-integrity/dotnet/` |
| `python` | [Mutmut](mutmut/README.md) | [Hypothesis](hypothesis/README.md) | pytest | `examples/test-integrity/python/` |
| `javascript` (and TypeScript) | [StrykerJS](stryker-js/README.md) | | Mocha | `examples/test-integrity/javascript/` |

```sh
python3 scripts/upstreams.py fetch --cache DIR TEST-07 TEST-08 TEST-09 TEST-10   # network; TEST-07 includes a 240 MB SDK
export UAG_CACHE=DIR
python3 scripts/test_integrity.py profile    --project P --cache DIR            # suitable tools, and present?
python3 scripts/test_integrity.py tests      --project P --report records/tests.xml
python3 scripts/test_integrity.py mutate     --project P --report records/mutation.json
python3 scripts/test_integrity.py properties --project P --report records/properties.json
```

Each run works on a throwaway copy, with a private home directory and, where `unshare -rn` works, no network but loopback. Exit codes: 0 PASS, 1 FAIL, 2 BLOCKED (the tool could not run), 3 INCONCLUSIVE.

### Policy

```json
"mutation": { "files": ["app.py"], "min_mutants": 15, "reviewed": [] },
"properties": { "min_examples": 100, "required": ["tests/test_app.py::test_total"] }
```

| Result of a mutant | Counted as | Effect |
|---|---|---|
| A test failed | killed, the only detection | |
| Every test passed, or no test reached it | survived, no coverage | FAIL |
| Timeout | timeout | INCONCLUSIVE until reviewed |
| Crash, internal error, no result | inconclusive | INCONCLUSIVE |
| Excluded by a comment or an option | ignored | FAIL until reviewed |
| Does not compile | invalid | reported |

`reviewed` names one mutant by `file`, `original` and `replacement`, says `as` `equivalent`, `timeout` or `ignored`, and gives a `reason`. The counts still show the mutant as what it was. A review that matches no mutant, or one in another state, fails the run. Whether a reason is right is a judgement that `test_integrity.py` does not check. For this repository's sample, `verify_phase2a.py` runs each reviewed timeout again without the mutation tool: a test must never finish, and none may fail, because a mutant that an assertion can catch needs no review.

### Completion claims

`scripts/check_completion.py run --results FORMAT:FILE` keeps a tool's result with the evidence. `check` judges that file and then runs the tool again, for which it needs `--cache DIR` or `UAG_CACHE`. A requirement lists what it needs in `required_tests` and `required_checks` (`mutation`, `properties`). Formats: `pytest-junit`, `mocha-json`, `vstest-trx`, `mutation`, `properties`, and `unittest`'s own output as before. Other test frameworks are not supported and are refused.

### The project's own dependencies

- **Python:** packages in the project's `.venv` are visible after the pinned ones.
- **JavaScript:** packages in the project's `node_modules` are linked beside the pinned ones; the pinned ones win.
- **.NET:** packages must already be on disk, in `NUGET_PACKAGES` or the cache, and match `packages.lock.json`.

### Limits

- Tested only on Linux x86-64 with the versions in the evidence record.
- The samples have one module each. Mutation testing a large project takes much longer, and a run is stopped after 15 minutes.
- One .NET test project per run. StrykerJS runs with Mocha only and does not check types.
- Killing every mutant shows that the tests notice changes to the code. It does not show that the requirement is right or complete.

## Running applications (Phase 2B)

Three tools that test software while it runs. A project declares only the capabilities it has, and a tool without its capability is rejected:

| Capability | Tool | Shown by | Sample |
|---|---|---|---|
| `web-ui` | [Playwright](playwright/README.md) | a `playwright.config` file | `examples/integration-validation/web/` |
| `service-integration` | [Testcontainers for .NET](testcontainers/README.md) | a C# project that references it | `examples/integration-validation/service/` |
| `http-api` | [Schemathesis](schemathesis/README.md) | the OpenAPI file named in the profile | `examples/integration-validation/api/` |

```sh
python3 scripts/upstreams.py fetch --cache DIR TEST-07 TEST-11 TEST-12 TEST-13   # network; TEST-12 needs the SDK of TEST-07 and Docker
export UAG_CACHE=DIR
python3 scripts/test_integrity.py  profile    --project P --cache DIR
python3 scripts/live_validation.py browser    --project P --report records/browser.json
python3 scripts/live_validation.py containers --project P --report records/containers.json
python3 scripts/live_validation.py api        --project P --report records/api.json
```

The profile of each sample shows the policy; `python3 scripts/live_validation.py --help` names every key.

### What a result means

| Result | Exit code | Meaning |
|---|---|---|
| `PASS` | 0 | Every test or check ran and passed, except approved exclusions |
| `FAIL` | 1 | The software, its tests or their evidence are wrong. Also: nothing ran, something was skipped without approval, the report contradicts the exit code |
| `BLOCKED` | 2 | The browser, Docker, an image or a pinned tool is not available. Nothing is known about the software |
| `INCONCLUSIVE` | 3 | For example a flaky browser test |
| `NOT_APPLICABLE` | 4 | The project does not declare the capability |

An application that does not start is a failure, not an infrastructure problem: starting it is part of what is tested.

An **exclusion** names one `test`, `operation` or `check` under `excluded` and gives a `reason`. It is counted as excluded, never as passed; one that matches nothing left out fails the run. Whether the reason is right is the owner's judgement.

### Completion claims for running applications

`check_completion.py` takes the formats `browser`, `containers` and `api`. `required_checks` may name them, and `required_tests` may name a browser test, a .NET test or an API operation such as `GET /quotes/{quote_id}`. A record of `browser` or `containers` is stale as soon as the project, or a program or pinned version of the framework that runs or judges the check, changes. A required test or operation may not be excluded, and a check that does not apply supports no claim.

### Limits of these runs

- Tested only on Linux x86-64 with the versions in the evidence record, on one small sample each.
- A relative `--report` lies inside the project; an absolute one is a place you chose elsewhere. A file that is no report of the framework is never replaced, and no link is followed.
- The adapter judges the reports the tools write. It cannot tell whether the tests ask the right questions, and it does not detect a forged report.
- A container run is not isolated from the network; see [its README](testcontainers/README.md#safety).
