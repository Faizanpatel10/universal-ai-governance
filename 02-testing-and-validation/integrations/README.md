# Test-integrity integrations (Phase 2A)

Four tools that show whether a test suite would notice wrong software. A project selects only those that fit its language, in the `testing` section of `uag-profile.json`:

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

## Policy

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

## Completion claims

`scripts/check_completion.py run --results FORMAT:FILE` keeps a tool's result with the evidence, and `check` judges that file again. A requirement lists what it needs in `required_tests` and `required_checks` (`mutation`, `properties`). Formats: `pytest-junit`, `mocha-json`, `vstest-trx`, `mutation`, `properties`, and `unittest`'s own output as before. Other test frameworks are not supported and are refused.

## The project's own dependencies

- **Python:** packages in the project's `.venv` are visible after the pinned ones.
- **JavaScript:** packages in the project's `node_modules` are linked beside the pinned ones; the pinned ones win.
- **.NET:** packages must already be on disk, in `NUGET_PACKAGES` or the cache, and match `packages.lock.json`.

## Limits

- Tested only on Linux x86-64 with the versions in the evidence record.
- The samples have one module each. Mutation testing a large project takes much longer, and a run is stopped after 15 minutes.
- One .NET test project per run. StrykerJS runs with Mocha only and does not check types.
- Killing every mutant shows that the tests notice changes to the code. It does not show that the requirement is right or complete.
