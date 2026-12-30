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
| `evidence` | every completion claim, by the completion gate |

Container and browser tests are not in CI; the policy says why. A required check that answers "not applicable" fails.

## The gate

`scripts/ci_results.py` returns `PASS` only if every required check has exactly one result that says `PASS`, whose own parts agree when they are judged again, whose job succeeded, and which was made for this commit and tree, this trusted commit, this policy and this run. Everything else keeps the gate closed: missing, failed, blocked, cancelled, skipped, contradictory, stale or unreadable.

A change to a protected file, a weaker policy or a removed test is not forbidden. It needs an approving review of **exactly this commit** by one of the `owners` in the trusted policy. After the approval, rerun the failed gate job.

The gate job asks GitHub for the reviews with `gh` and `jq`, page by page. If a request fails or the answer is not a list of reviews, the job ends without a verdict; that is never taken for "no reviews". The workflow also tells the gate which commit was asked for, and the gate refuses to judge another one. `scripts/gate_rehearsal.py` runs these steps as they stand in the workflow, with the real `gh` and `jq` against a stand-in API.

## Untrusted code

- `pull_request` is used, never `pull_request_target`. The token is read-only, and no secret exists.
- The candidate's code runs only in `tests` and `integration`, in a sandbox: own user, mount, process and network namespaces, loopback only, no capabilities, a clean environment. Home directories, `/run` with the Docker socket, and temporary directories are replaced by empty ones, so results, workspace and the files that steer later steps are out of reach.
- Hosted Ubuntu 24.04 forbids such namespaces to ordinary programs. One step lifts that on the disposable machine.
- The privileged workflow never fetches the candidate. It reads JSON through the API, checks each artifact against the digest GitHub recorded, and prints candidate text without workflow commands.
- GitHub takes `governance.yml` from the pull request. If its workflow files differ from the trusted ones, the verdict demands the owner's approval, because the results could then be invented. For this it compares the files, links and submodules in `.github` with GitHub's list for the commit. GitHub lists folders too; they are left out after the ids of all folders were computed again from their contents, so a list that is cut off, incomplete or altered is refused.

## Rules for workflows

[`workflow-policies/workflows.rego`](../workflow-policies/workflows.rego), evaluated by Conftest, refuses: privileged triggers; `permissions` missing, `write-all` or writing (except `statuses` in the verdict workflow); actions not pinned to a commit; other runners than `ubuntu-24.04`; containers and services; jobs without a time limit; expressions inside scripts; secrets; `continue-on-error`; checkouts that keep credentials; pull request workflows without `concurrency`. A planted bad workflow must trip every rule in each run.

## Use it locally

```sh
python3 scripts/ci.py run --base TRUSTED --candidate CANDIDATE --cache DIR --results OUT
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
