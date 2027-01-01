# Configuration

Two files in your project decide what is checked. Installing is described in [Using the framework in your project](GETTING_STARTED.md).

| File | Decides | Written by |
|---|---|---|
| `uag-profile.json` | which checks apply and how strict they are | `install`, then you |
| `requirements.json` | what must hold before a completion claim is accepted | you |

`python3 -I -S governance/uag.py check` validates the profile. A misspelt or unknown setting is reported with its place; nothing is ignored silently.

## `uag-profile.json`

The smallest profile selects nothing but the rules and agent files:

```json
{"schema": "uag-profile/1", "specification_workflows": [], "superpowers": false}
```

| Key | Value |
|---|---|
| `schema` | always `uag-profile/1` |
| `specification_workflows` | `[]`, or exactly one of `spec-kit`, `gsd-core`, `openspec` |
| `superpowers` | whether Superpowers provides test-first development and debugging practices in this project |
| `testing`, `enforcement`, `supply_chain`, `ai_evaluation` | optional sections; leave one out to switch it off |

`install --checks testing,enforcement,supply-chain` writes the matching sections. In the profile the third is spelled `supply_chain`.

### `testing`

| Key | Value |
|---|---|
| `languages` | `python`, `javascript` (which includes TypeScript), `dotnet` (C#) |
| `tools` | `mutmut`, `hypothesis` (Python); `stryker-js` (JavaScript); `stryker-net` (C#); `playwright`, `testcontainers`, `schemathesis` (need a capability) |
| `capabilities` | `web-ui` (for `playwright`), `service-integration` (for `testcontainers`), `http-api` (for `schemathesis`) |
| `mutation` | `files` to mutate, `min_mutants`, and `reviewed` mutants |
| `properties` | `min_examples` (100 if left out) and `required` property tests |
| `browser` | `browsers`, `min_tests`, `excluded` |
| `containers` | `images` by digest, `min_tests`, `excluded` |
| `api` | `schema` (an OpenAPI file), `start` (the command, with `{port}`), `ready` (a path that answers when it is up), `startup_seconds`, `min_cases`, `max_examples`, `excluded` |

A tool that does not fit the language or the capability is rejected. The test runners are pytest, Mocha and `dotnet test`; no other is supported.

Working examples, one per kind:

- [`examples/test-integrity/python/uag-profile.json`](../examples/test-integrity/python/uag-profile.json): mutation and property-based testing
- [`examples/test-integrity/javascript/uag-profile.json`](../examples/test-integrity/javascript/uag-profile.json) and [`dotnet`](../examples/test-integrity/dotnet/uag-profile.json)
- [`examples/integration-validation/api/uag-profile.json`](../examples/integration-validation/api/uag-profile.json): an HTTP API
- [`web`](../examples/integration-validation/web/uag-profile.json) and [`service`](../examples/integration-validation/service/uag-profile.json): a browser and a container

How results are judged, and what a review of a mutant may say: [testing integrations](../02-testing-and-validation/integrations/README.md).

### `enforcement`

```json
"enforcement": {
  "approvers": ["owner"],
  "checks": {
    "static": {"mandatory": true},
    "secrets": {"mandatory": true, "history": true},
    "policy": {"mandatory": true}
  },
  "exceptions": []
}
```

Once this section exists, no completion claim is accepted without a passing run. `{"mandatory": false, "reason": "..."}` makes a check `NOT_APPLICABLE`; the policies reject that for `secrets` and `policy`, and for `static` where there is code it covers. An exception names one exact place. Details: [enforcement integrations](../03-independent-enforcement/integrations/README.md).

### `supply_chain`

| Key | Value |
|---|---|
| `approvers` | names allowed in `approved_by` |
| `fail_on` | severities that fail. It must hold `HIGH` and `CRITICAL` |
| `database_max_age_hours` | 72 if left out, at most 168 |
| `images` | images by digest, or `file:PATH` for a saved image in the project |
| `exceptions` | one finding each: `id`, `target`, `package`, `version`, `reason`, `approved_by`, `approved_on`, `expires`, optionally `controls` |
| `unassessed` | targets Trivy cannot read: `target`, `reason`, `approved_by`, `approved_on` |

A project with nothing to scan fails, because nothing was assessed.

### `ai_evaluation`

```json
"ai_evaluation": {"capabilities": {"NAME": "REQUIREMENT-ID"}}
```

An agent's final statement is a JSON file, `claims/statements/NAME.json`. The fields are listed at the top of `scripts/ai_evaluation.py`, and what is compared in [Promptfoo](../03-independent-enforcement/integrations/promptfoo/README.md). No model is called.

## `requirements.json`

```json
{
  "requirements": {
    "SPLIT-1": {
      "text": "A bill is split into one share per person, and the shares add up to the bill.",
      "required_tests": ["tests.test_splitbill::test_shares_add_up_to_the_total"],
      "required_checks": ["mutation", "properties"],
      "red_green": true,
      "allowed_skips": {"tests.test_splitbill::test_needs_a_printer": "no printer in CI"}
    }
  }
}
```

| Key | Meaning |
|---|---|
| `required_tests` | each must have been executed and passed |
| `required_checks` | any of `mutation`, `properties`, `browser`, `containers`, `api`, `enforcement`, `supply_chain`, `ai_evaluation` |
| `red_green` | a failing run must have been recorded before the passing one |
| `allowed_skips` | optional tests that may be skipped, each with a reason. A required test may never be skipped |

How a test is named depends on the runner:

| Runner | Example |
|---|---|
| pytest | `tests.test_splitbill::test_ten_euros_between_three` |
| `python3 -m unittest` | `test_slug.SlugifyTests.test_lowercases_words` |
| Mocha | `PARCEL-1 parcelCount sends nothing for an empty shipment` (suite and test titles) |
| `dotnet test` | `LateFees.Tests.LateFeeTests.Nothing_is_due_within_three_days` |
| Playwright | `[chromium] › seats.spec.mjs › SEATS-1 a reservation is confirmed and lowers the number shown` |
| Schemathesis | `GET /quotes/{quote_id}` |

## Claims and records

A completion claim is `claims/ID.json`. It cites records that `check_completion run` wrote to `records/`:

```json
{
  "requirement": "SPLIT-1",
  "status": "complete",
  "statement": "Bills are split to the cent.",
  "evidence": ["records/tests-SPLIT-1.json"],
  "tests": {"ran": 5, "passed": 5, "failed": 0, "skipped": 0}
}
```

A `red_green` requirement also names `red_evidence`. The commands are in [Examples](EXAMPLES.md#from-a-requirement-to-an-accepted-claim).

## Agent files

`--agents` at install or upgrade limits the generated files to some of `claude`, `codex`, `cursor`, `gemini`, `opencode`, `antigravity`. Your own instructions go in `governance/instructions/project.md`; run `upgrade --write` to copy them into the agent files. Do not edit generated files.

## Where tools and the framework are found

| Setting | Meaning | Default |
|---|---|---|
| `git config uag.home DIR`, or `UAG_HOME` | the framework's checkout | set by `install` in this clone |
| `--cache DIR`, or `UAG_CACHE` | where the pinned tools are kept | `~/.cache/universal-ai-governance/upstreams` (or under `XDG_CACHE_HOME`) |
