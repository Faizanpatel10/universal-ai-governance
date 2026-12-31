# CI: the required checks and the gate

**Status:** implemented, and run by GitHub for test pull requests since 2026-12-30; `docs/PROJECT_STATE.md` has the results. **Nothing enforces it**: branch protection is only [proposed](branch-protection.md).

## Automatic is not independent

A workflow that runs by itself is a convenience. It is independent enforcement only if all three hold:

1. **The judge is out of the author's reach.** The policy, the scripts and the workflow that decide come from a revision the author of the change cannot alter.
2. **The result cannot be faked.** Code of the candidate cannot write results, and somebody else reads them again.
3. **The result is binding.** GitHub refuses the merge without it.

This design provides 1 and 2. Point 3 needs branch protection, which the owner has not activated. Until then every check here can be ignored by merging anyway.

## How it works

```text
pull request ─► governance.yml ─► uag-checks.yml (reusable, read-only token)
                                    plan     required checks, read from the TRUSTED revision
                                    check    nine jobs; trusted programs examine the candidate
                                    gate     first verdict
                 finished ─► governance-verdict.yml (from the DEFAULT BRANCH, may set one status)
                                    reads run, jobs and artifacts through the API, judges again,
                                    sets "uag/verdict" on the exact commit
```

| Directory in a job | Holds | Treated as |
|---|---|---|
| `framework` | the programs that judge, at a trusted commit | trusted |
| `base` | the trusted revision of the project, with its `governance/ci-policy.json` | trusted |
| `candidate` | the commit under test | data |

| Check | What it does |
|---|---|
| `changes` | compares the candidate with the trusted revision: protected files, weaker policies, removed or skipped tests |
| `workflows` | the candidate's workflows against the [rules](#rules-for-workflows) |
| `profiles` | which checks each project selects; registry and generated agent files |
| `tests` | the candidate's test suite, in the sandbox |
| `integration` | API, property and mutation tests of the samples, in the sandbox |
| `dependencies` | [Trivy](../integrations/trivy/README.md) on lock files, configuration and images |
| `enforcement` | [Semgrep, Gitleaks and Conftest](../integrations/README.md) |
| `evaluation` | [Promptfoo](../integrations/promptfoo/README.md) |
| `evidence` | every completion claim, by the completion gate: first its records, then everything it cites is run again in the sandbox, with `unittest`, pytest, Mocha, `dotnet test`, the mutation tools, Hypothesis, Schemathesis and the enforcement tools. A claim that rests on a check listed under `not_in_ci` is `BLOCKED`, except in the projects under [`local_only`](#checks-that-only-run-locally) |

Container and browser tests are not in CI; see [below](#checks-that-only-run-locally). A required check that answers "not applicable" fails.

## The gate

`scripts/ci_results.py` returns `PASS` only if every required check has exactly one result that says `PASS`, whose own parts agree when they are judged again, whose job explicitly reported success, and which was made for this commit and tree, this trusted commit, this policy and this run. Everything else keeps the gate closed: missing, failed, blocked, cancelled, skipped, contradictory, stale or unreadable.

Inside the run, GitHub gives the gate job one conclusion for all nine jobs. Only `success` opens the gate. The verdict on the finished run reads every job from the API: a job without a conclusion, one that is still open, a missing one, or two jobs for one check keep it closed.

The results of single tests, the summary and the exit code of the test suite must agree. A test that is listed twice, or a log with two summaries, is refused.

A change to a protected file, a weaker policy or a removed test is not forbidden. It needs an approving review of **exactly this commit** by one of the `owners` in the trusted policy. After the approval, rerun the failed gate job.

The gate job asks GitHub for the reviews with `gh` and `jq`, page by page. If a request fails or the answer is not a list of reviews, the job ends without a verdict; that is never taken for "no reviews". The workflow also tells the gate which commit was asked for, and the gate refuses to judge another one. `scripts/gate_rehearsal.py` runs these steps as they stand in the workflow, with the real `gh` and `jq` against a stand-in API.

## Checks that only run locally

Testcontainers needs the Docker socket and Playwright needs Chromium's sandbox. Untrusted code gets neither in CI. The policy therefore names two samples, and nothing else, under `local_only`, each with the one check that CI leaves out:

| Sample | Check | In CI |
|---|---|---|
| `examples/integration-validation/service` | `containers` | `LOCAL_ONLY`, `NOT_RUN` |
| `examples/integration-validation/web` | `browser` | `LOCAL_ONLY`, `NOT_RUN` |

- **What CI still checks for them:** their profile, that requirement, claim, required tests and records fit together, that no record, log or report was altered, static analysis, secrets and dependencies. Any problem fails `evidence`.
- **What CI says:** a line `LOCAL_ONLY ...: runtime verification NOT_RUN` in the result, in the verdict and in the description of the commit status. `PASS` for `evidence` or the gate does not cover these two checks. A result that leaves the line out, or says anything but `NOT_RUN`, closes the gate.
- **When old evidence ends:** the record of a local run holds a digest of the project and one of the framework's programs and pinned versions that run and judge the check. After a change of any of them `evidence` fails with `E_STALE`, until the check was run and recorded again on a computer that has the tools. In this repository the candidate's own programs are compared, not the trusted ones.
- **Every other project** stays under the old rule: a claim that rests on such a check is `BLOCKED`. Adding a project or a check to these lists counts as a weaker policy and needs an owner's approval.

### How the programs are started

The workflows start `ci.py` with `python3 -I -S`, and `ci.py` starts the framework's tools in the same way, so neither `PYTHONPATH` nor a file of the candidate changes what they load. The Python for these tools is the one that the kernel says is running, not the one that `PYTHONEXECUTABLE` or `__PYVENV_LAUNCHER__` names. The workflows set neither. The check `tests` runs `python3 -m unittest` through `scripts/isolated_runner.py`: with `-m` alone Python would have taken a `unittest.py` at the top of the candidate for the test runner. Another command in the policy is run as it stands, so it has to protect itself.

### Before a release

```sh
python3 -I -S scripts/ci.py runtime --base DIR --candidate DIR --cache CACHE --results OUT
```

This runs the two checks for real and must print `PASS` for exactly the commit to be released. `DIR` is a clean clone of it. It starts the project's code without the sandbox, so use it only for code that you would run yourself. At GitHub it refuses to run. Nothing enforces this step: there is no release workflow, a record can be made by hand, and the gate sees only whether the record is current. Whoever releases has to run it.

## Untrusted code

- `pull_request` is used, never `pull_request_target`. The token is read-only, and no secret exists.
- The candidate's code runs only in `tests`, `integration`, `evidence` and, if its profile selects statements, `evaluation`, in a sandbox: own user, mount, process and network namespaces, loopback only, no capabilities, a clean environment. Home directories, `/run` with the Docker socket, and temporary directories are replaced by empty ones, so results, workspace and the files that steer later steps are out of reach.
- Hosted Ubuntu 24.04 forbids such namespaces to ordinary programs. One step lifts that on the disposable machine.
- The privileged workflow never fetches the candidate. It reads JSON through the API, checks each artifact against the digest GitHub recorded, and prints candidate text without workflow commands.
- GitHub takes `governance.yml` from the pull request. If its workflow files differ from the trusted ones, the verdict demands the owner's approval, because the results could then be invented. For this it compares the files, links and submodules in `.github` with GitHub's list for the commit. GitHub lists folders too; they are left out after the ids of all folders were computed again from their contents, so a list that is cut off, incomplete or altered is refused.

## Rules for workflows

[`workflow-policies/workflows.rego`](../workflow-policies/workflows.rego), evaluated by Conftest, refuses: privileged triggers; `permissions` missing, `write-all` or writing (except `statuses` in the verdict workflow); actions not pinned to a commit; other runners than `ubuntu-24.04`; containers and services; jobs without a time limit; expressions inside scripts; secrets; `continue-on-error`; checkouts that keep credentials; pull request workflows without `concurrency`. A planted bad workflow must trip every rule in each run.

## Use it locally

```sh
python3 -I -S scripts/ci.py run --base TRUSTED --candidate CANDIDATE --cache DIR --results OUT
```

Both are clean checkouts. The programs are those next to `ci.py`, so start it from a trusted checkout. This is a rehearsal: you control everything it runs on.

## Use it in another project

1. Add `governance/ci-policy.json` with the project's `owners`, `protected` paths, `projects` and `checks`, and a profile.
2. Call the reusable workflow at a full commit, and give the same commit as the framework:

```yaml
jobs:
  checks:
    uses: Faizanpatel10/universal-ai-governance/.github/workflows/uag-checks.yml@FULL_COMMIT
    permissions: {contents: read, pull-requests: read}
    with:
      framework-repository: Faizanpatel10/universal-ai-governance
      framework-ref: FULL_COMMIT
      base: ${{ github.event.pull_request.base.sha }}
      candidate: ${{ github.event.pull_request.head.sha }}
      candidate-repository: ${{ github.event.pull_request.head.repo.full_name }}
      pull-request: ${{ github.event.pull_request.number }}
```

This has not been tried. `governance-verdict.yml` expects the framework in the same repository, so another project has to adapt it.

## The first pull request

The trusted revision must contain the policy. The one that introduces it has none to be judged by, so its result is `BLOCKED` with `E_NO_TRUSTED_REVISION`. In this repository the programs were missing on `main` as well, so the jobs failed before that, and so did the run on `main` after the merge. The owner has to review and merge that one by hand, once.

## Limits

- A test suite can print what it likes. The gate sees a removed or skipped test, not one that was emptied; that is for the reviewer.
- Someone who may push branches to this repository can add a workflow with `statuses: write` and set `uag/verdict` themselves. See the [proposal](branch-protection.md).
- Results are bound to the default branch at that moment. When it moves on, the pull request must be brought up to date.
- The sandbox shares the kernel with the job. On a hosted runner that machine is discarded afterwards.
