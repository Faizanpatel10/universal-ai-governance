# Independent enforcement integrations

Phase 3A: four tools that run locally and whose result a completion claim cannot override. **Local checks are not independent enforcement**: whoever can write to the repository can change or skip them. Phase 3B adds four tools and [CI](../ci/README.md), which GitHub runs, but which blocks no merge without branch protection.

| Phase 3B | Tool | Used by |
|---|---|---|
| vulnerable dependencies, misconfigurations, images | [Trivy](trivy/README.md) | `scripts/supply_chain.py` |
| statements of an agent against the records | [Promptfoo](promptfoo/README.md) | `scripts/ai_evaluation.py` |
| running jobs | [GitHub Actions Runner](actions-runner/README.md) | GitHub; `scripts/runner_check.py` checks the pinned one |
| rehearsing a workflow locally | [Act](act/README.md) | `scripts/local_ci.py` |

The rest of this page is about the four of Phase 3A:

| Check | Tool | Looks at |
|---|---|---|
| `static` | [Semgrep](semgrep/README.md) | Python, JavaScript, TypeScript and C# files, with this repository's rules |
| `secrets` | [Gitleaks](gitleaks/README.md) | all files, and the Git history |
| `policy` | [Conftest](conftest/README.md) | profile, requirements, claims and records, and the results of the other two |
| the hook | [pre-commit](pre-commit/README.md) | runs the three on what a commit would record |

```sh
python3 scripts/upstreams.py fetch --cache DIR ENF-14 ENF-17 ENF-18 ENF-19   # network
export UAG_CACHE=DIR
python3 scripts/enforce.py profile --project P --cache DIR                   # which checks apply, and are the tools there?
python3 scripts/enforce.py run     --project P --report records/enforcement.report.json
python3 -I -S scripts/local_hook.py install --project P --cache DIR                # optional
```

## Profile

A project opts in with an `enforcement` section in `uag-profile.json`:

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

`{"mandatory": false, "reason": "..."}` makes a check `NOT_APPLICABLE`. The policies reject that for `secrets` and `policy` always, and for `static` where the project has code it covers. A check the profile does not mention still runs.

## Results

| Status | Exit | Meaning |
|---|---|---|
| `PASS` | 0 | Every mandatory check ran, proved that it works, and found nothing |
| `FAIL` | 1 | A finding, a violated policy, contradictory evidence, nothing to scan, or an unusable profile |
| `BLOCKED` | 2 | A tool is missing, altered or failed, or did not cover everything; no network isolation; an unsafe document |
| `NOT_APPLICABLE` | 4 | The project has no `enforcement` section |

Each run also scans planted violations, so "nothing found" is accepted only from a scanner that finds something. Missing, malformed or incomplete scanner output is never clean.

## Exceptions

An entry names one check, rule and file and the exact place, with `reason`, `approved_by` (one of `approvers`) and `approved_on`:

- `static`: `line`, the exact source line.
- `secrets`: `value`, a public hexadecimal digest, and `context`, the text before it. Nothing else can be excepted.

There are no exceptions for directories, patterns or whole rules. One that matches nothing fails the run. An approver is only a name in a file that the agent can edit; the owner has to review it.

## Completion claims

In a project with an `enforcement` section, `check_completion.py` accepts no claim without enforcement evidence:

```sh
python3 scripts/check_completion.py run --project P --requirement ID --out enforcement \
  --results enforcement:records/enforcement.report.json -- python3 scripts/enforce.py run --report records/enforcement.report.json
```

It judges the kept report under today's profile, then runs the enforcement checks again. In the other direction, `enforce.py` compares claims with their records only and runs no tests of the project. A failed or blocked check, a report of staged files only, and one made before the files, policies, rules or pins changed all reject the claim, whatever its statement says. Record the tests first, then enforcement, then write the claim.

## Limits

- Tested on Linux x86-64 only.
- The tools run only in a network namespace (`unshare -rn`). A computer or container that does not allow one gets `BLOCKED`; there is no fallback.
- Documents for the policies are limited in size, nesting, numbers and types; a refused one is `BLOCKED`. The limits, and the known advisories of the tools' dependencies: [ADVISORIES.md](ADVISORIES.md).
- Reports are ordinary files. Someone with write access can forge a consistent set.
- Files that Git ignores are not scanned, and links are not followed.
- The profile is a file in the project. Removing its `enforcement` section also removes the gate's demand for evidence. The hook refuses such a commit, but only a protected review can prevent it.
