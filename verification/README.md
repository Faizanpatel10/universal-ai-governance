# Verification and evidence

## Layout

| Path | Contents |
|---|---|
| `acceptance/phase-0.json`, `phase-1a.json`, `phase-1b.json`, `phase-2a.json`, `phase-2b.json`, `phase-3a.json`, `phase-3b.json`, `phase-4.json` | Criteria of each phase, each naming the check that decides it |
| `evidence/phase-0/record.json` | Machine-generated results of the last run |
| `evidence/phase-0/logs/` | Sanitized command output |
| `evidence/phase-0/upstream-snapshot.json` | What GitHub reported about the 21 upstreams, with a timestamp |
| `evidence/phase-1a/record.json`, `logs/` | The same for Phase 1A |
| `evidence/phase-1a/registry/` | One evidence file for each status the registry claims for GOV-01, GOV-03 and GOV-05 |
| `phase-1a-closure.md` | Written by hand: the owner's manual check, the separate Gitleaks run and the review of the criteria |
| `evidence/phase-1b/record.json`, `logs/`, `registry/` | The same for Phase 1B, which covers Phase 1 as a whole; one evidence file for each status the registry claims for all six of GOV-01 to GOV-06 |
| `evidence/phase-2a/record.json`, `logs/`, `registry/` | The same for Phase 2A, with one evidence file for each status the registry claims for TEST-07 to TEST-10 |
| `evidence/phase-2b/record.json`, `logs/`, `registry/` | The same for Phase 2B, for TEST-11 to TEST-13 |
| `evidence/phase-3a/record.json`, `logs/`, `registry/` | The same for Phase 3A, for ENF-14 and ENF-17 to ENF-19 |
| `evidence/phase-3b/record.json`, `logs/`, `registry/` | The same for Phase 3B, for ENF-15, ENF-16, ENF-20 and ENF-21 |
| `evidence/remediation-2026-12-30/record.json`, `registry/` | The checks repeated after the dependency remediation of that day, and evidence for GOV-06 and TEST-12 after their changes. Written by `scripts/verify_remediation.py` |
| `evidence/phase-4/record.json`, `logs/` | The same for Phase 4, which integrates no upstream |
| `phase-5-remediation.md` | Written by the implementing agent: what was changed for each finding of the Phase 5 audit, and what is left |
| `phase-5-changes.json` | Every file, apart from prose, that the Phase 5 remediation changed against the Phase 4 merge, with its hash before and after and the reason. Kept as it was |
| `phase-6-changes.json` | Every file that differs from `240b780`, the merge that closed out Phase 5, apart from `docs/`, `README.md` and the release report, with the same fields. `tests/test_phase5_changes.py` refuses any other difference |
| `acceptance/daily-readiness-s1.json`, `acceptance/integration-extensibility.json` | Criteria of two follow-ups of Phase 6, each naming its tests and the planted faults that prove them. They have no evidence record |
| `evidence/integrations/` | One file for each status of an integration added beside the 21, written by `scripts/integration_registry.py record`. It does not exist while there is none |
| `phase-6-release.md` | Written by the implementing agent: the checks of the first public preview, criterion by criterion, and what is open |
| `phase-1-assessment.md` | Written by the implementing agent: Phase 1 against the 15 roadmap criteria, and the owner's manual check |
| `phase-2-assessment.md` | Written by the implementing agent: Phase 2 against the five roadmap criteria |
| `phase-3-assessment.md` | Written by the implementing agent: Phase 3 against the five roadmap criteria |

## Phase 1A

`python3 scripts/verify_phase1a.py --cache DIR` runs every Phase 1A criterion against the real pinned upstreams and writes the record. It needs the cache from `scripts/upstreams.py fetch`, the network, Node.js and Claude Code. `--only NAME` runs single checks and records nothing. `--check` judges the stored record without the network or the cache.

| Exit code | Meaning |
|---|---|
| 0 | Every criterion is `PASS` |
| 1 | A criterion is `FAIL`, or with `--check` the record is stale, altered or unsupported |
| 2 | The run could not start |
| 3 | Nothing failed, but something is `NOT_RUN`, `BLOCKED` or `PARTIAL` |

The best result today is 3, with the verdict `PARTIAL`, because P1A-AC19 is a manual check by the owner that the verifier always reports as `NOT_RUN`. The owner's report of that check is in [`phase-1a-closure.md`](phase-1a-closure.md) and does not change the verdict.

- **Phase 0 stays as it was.** Its verifier, criteria and evidence are unchanged. They describe the Phase 0 merge, so `verify_phase0.py --check` reports them stale here. The Phase 1A verifier runs that command in a clean clone of the merge, where it must pass, and repeats the Phase 0 checks that still apply on the current files.
- **What `--check` repeats:** the checks that depend only on files and history. It does not rerun the unit tests, fault injection, Claude Code or Context7; for those it checks that the record and logs are unaltered and consistent.
- **Before and after a commit** the rules are those described below for Phase 0, with the evidence directory of this phase left out of the digest.

## Phase 1B

`python3 scripts/verify_phase1b.py --cache DIR` runs every Phase 1B criterion and writes `evidence/phase-1b/`. It needs what Phase 1A needs, plus Node.js 24 and util-linux `unshare`: Spec Kit, GSD Core and OpenSpec run only inside a network namespace with no network, from throwaway homes and copies. Exit codes, `--only` and `--check` work as for Phase 1A, and the best result is again 3, `PARTIAL`, because P1B-AC28 is the owner's manual check.

- **Phase 0 and Phase 1A stay as they were.** Their verifiers, criteria and evidence are unchanged. `verify_phase1b.py` runs `verify_phase1a.py --check` and the Phase 1A unit tests in a clean clone of the Phase 1A merge, `verify_phase0.py --check` in a clean clone of the Phase 0 merge, and repeats the checks of both that still apply on the current files.
- **Two earlier tests were adjusted for the new scope.** `tests/test_verify_phase1a.py` now runs Phase 1A's file checks on a copy holding exactly the Phase 1A merge, as Phase 1A did for Phase 0, with every assertion unchanged. `tests/test_upstreams.py` expects six pinned upstreams instead of three.
- **What the workflow checks show.** The generative steps of each workflow were carried out once by the implementing agent; the results are the committed samples in `examples/`. The verifier re-runs each tool's own deterministic gates on them, breaks copies to show the gates and `spec_trace.py` reject what they should, and replays GSD Core's continuation onto the saved paused state. It calls no model.

## Phase 2A

`python3 scripts/verify_phase2a.py --cache DIR` runs every Phase 2A criterion and writes `evidence/phase-2a/`. It needs what Phase 1B needs except the hosted Context7 lookup. No system .NET is needed; the pinned SDK is in the cache. Exit codes, `--only` and `--check` work as for Phase 1B. No criterion is manual, so the best result is 0.

- **Two deliberate faults per language.** The verifier combines each sample in `examples/test-integrity/` with a broken implementation and a weak test suite. The good suite must fail on the broken code, the weak suite must miss it, and mutation testing must expose the weak suite.
- **Independent checks run at the same time.** The unit tests run one process per module; each module needs a clean summary of its own, and together they must run every defined test.
- **Earlier phases stay as they were.** Their evidence is checked in clean clones of their merges, and the Phase 1 checks that still apply are repeated, unmodified, on the current files. `tests/test_verify_phase1b.py` now runs Phase 1B's file checks on a copy that holds exactly the Phase 1 merge, as was done before for Phase 1A, with every assertion unchanged.

## Phase 2B

`python3 scripts/verify_phase2b.py --cache DIR` runs every Phase 2B criterion and writes `evidence/phase-2b/`. It needs what Phase 2A needs, plus a local Docker daemon the caller may use, with the pinned service image already pulled by `upstreams.py fetch`. Exit codes, `--only` and `--check` work as before. No criterion is manual, so the best result is 0.

- **One defect at a time.** Each sample in `examples/integration-validation/` runs as it is, then with each defect of `variants.json`. The real tool must reject each for the reason that the entry names.
- **Infrastructure is taken away for real:** a browser without one of its files, an unreachable Docker socket, a missing image, altered tools. Each must be `BLOCKED`.
- **Earlier phases stay as they were.** Their evidence is checked in clean clones, and the Phase 2A checks that still apply, including its Phase 1 regression, run unmodified on the current files. `tests/test_verify_phase2a.py` now runs Phase 2A's file checks on a copy that holds exactly the Phase 2A merge, with every assertion unchanged, and `tests/test_upstreams.py` expects thirteen pinned upstreams instead of ten.
- **Docker is shared with whoever uses the machine.** A container or volume that somebody else adds or removes during the run makes P2B-AC17 fail; run it again.
- **Temporary files** go to `TMPDIR`, by default `/tmp`. Keep at least 2 GB free there, or set `TMPDIR` to a directory on a disk. A full one gives `BLOCKED` or `FAIL`, never a pass.

## Phase 3A

`python3 scripts/verify_phase3a.py --cache DIR` runs every Phase 3A criterion and writes `evidence/phase-3a/`. It needs what Phase 2B needs, because it repeats the Phase 2B checks that still apply. Exit codes, `--only` and `--check` work as before. No criterion is manual, so the best result is 0.

- **One violation at a time.** The sample in `examples/local-enforcement/` runs as it is, then with each violation of `variants.json`. Real commits, hooks and histories are made in throwaway repositories only.
- **Tools are taken away for real:** each of the four is removed and altered, and policies and rules are broken in a copy of the scripts. Each must be `BLOCKED`.
- **This repository is scanned too,** its files and every commit, with the one documented exception.
- **Earlier phases stay as they were.** `tests/test_verify_phase2b.py` now runs Phase 2B's file checks on a copy that holds exactly the Phase 2B merge, with every assertion unchanged, and `tests/test_upstreams.py` expects seventeen pinned upstreams instead of thirteen.
- **The computer is compared before and after.** P3A-AC18 fails if anything it compares changes, also by somebody else: a Docker container, or the settings of a running Claude Code session. Run it again when the computer is quiet.

## Phase 3B

`python3 scripts/verify_phase3b.py --cache DIR` runs every Phase 3B criterion and writes `evidence/phase-3b/`. It needs what Phase 3A needs, 3 GB more in the cache, and a vulnerability database that is not too old (`trivy_database.py fetch`). Exit codes, `--only` and `--check` work as before.

- **Expect exit 3, `PARTIAL`,** at best. P3B-AC16 (GitHub ran the workflows) and P3B-AC17 (branch protection is active) read GitHub's public API. The record has `PASS` for P3B-AC16. P3B-AC17 is `NOT_RUN`: the owner deferred branch protection as an optional future configuration. P3B-AC15 runs the checks CI requires on this repository; one vulnerability is excepted there with the owner's approval.
- **Two criteria accept listed changes.** P3B-AC02 and P3B-AC19 compare the files and entries of earlier phases with the Phase 3A merge and accept only those in `acceptance/phase-3b-authorized-changes.json`.
- **Local demonstrations are labelled.** `ci.py` runs the checks and the gate as the workflows would, on a disposable project, with attacks and tampered results. That shows the logic, not that GitHub ran it.
- **Results change with the database.** A new advisory can change P3B-AC08 or P3B-AC15 although no file changed.
- **Earlier phases stay as they were.** `tests/test_verify_phase3a.py` now runs Phase 3A's file checks on a copy that holds exactly the Phase 3A merge, with every assertion unchanged, and `tests/test_upstreams.py` expects twenty-one pinned upstreams instead of seventeen.

## Phase 4

`python3 scripts/verify_phase4.py --cache DIR` runs every Phase 4 criterion and writes `evidence/phase-4/`. It needs the cache with the tools of Phases 2A, 3A and 3B, a vulnerability database that is not too old, Claude Code, Docker for the checks that CI requires, and the network for one look at `main`. No criterion is manual, so the best result is 0. Exit codes, `--only` and `--check` work as before.

- **A throwaway framework and throwaway projects.** The files under test become one commit in a clone; sample projects are set up from it with the real command line and an empty home directory, then compared file by file.
- **Earlier phases are not repeated.** Phase 3B's evidence, which covers the earlier ones, is checked in a clean clone of its merge, and the controls, criteria, verifiers and evidence of all earlier phases must be unchanged since. The nine checks that CI requires run once.
- **Faults are chosen.** `fault_inject.py --since COMMIT` injects those whose file or test module changed since the Phase 3B merge. The record says how many were not repeated.

## Phase 5

[`phase-5-remediation.md`](phase-5-remediation.md) goes through the twelve findings of the independent audit: cause, change, tests, output and what is left. It is written by the agent that made the changes and is no evidence record; the auditor retests. That independent retest is outstanding: Codex blocked it.

- `tests/test_audit_regressions.py` has one class per finding and uses only what the audited commit has too. Copied into a checkout of `ea7bd16` it fails there, apart from its positive controls.
- **The Phase 4 verifier is not run on this branch.** It requires that the controls of earlier phases are unchanged, and the audit asked for changes to them. Verifiers, criteria and recorded evidence are as they were; the Phase 4 evidence is checked in a clean clone of its merge.
- **Phase 3B's file rule is tested on its own merge.** One test in `tests/test_verify_phase3b.py` now uses a copy that holds exactly that merge, with every assertion unchanged, as Phases 3A and 3B did with the tests before them.

## Phase 6

Release preparation has no verifier and no evidence record of its own. [`phase-6-release.md`](phase-6-release.md) is the implementing agent's report, with the commands and their results; it is not an independent verification.

- The test of documented changes keeps its file name and moved its baseline from the Phase 4 merge `ea7bd16` to `240b780`, which holds the remediation and its list. The Phase 5 list is now compared like every other file.
- The records of Phases 0 to 4 are unchanged and describe their own merges.

## Completion claims

`scripts/check_completion.py` is the machine-checked part of the Superpowers verification workflow. `run` records a command, its exit code, its test results and a digest of the project's files. `check` first judges a claim against such records. A record is history, and a file that anyone can write. So `check` then runs everything the claim cites again, on a copy of today's files, with the framework's own interpreter and tools, and only that makes a claim `ACCEPTED`; `spec_trace.py` needs it for `TRACED`. What cannot be run again is `BLOCKED`. The record of a container or browser check also ends with a change of the framework's programs or pinned versions that run it (`E_STALE`), because CI cannot repeat it. `check --recorded` stops after the records and says `CONSISTENT`, which accepts nothing. Only authorized test runners can support a claim; the record of any other command is an observation. `examples/verification-demo/` shows it. Since Phase 2A, `run --results FORMAT:FILE` also keeps the machine-readable results of pytest, Mocha, vstest, the mutation tools and Hypothesis, and `check` judges them; `examples/test-integrity/` shows that. Phase 2B adds the reports of `live_validation.py`; `examples/integration-validation/` shows those. Phase 3A adds the report of `enforce.py`, which every claim needs in a project with an `enforcement` section; `examples/local-enforcement/` shows that. Phase 3B adds the reports of `supply_chain.py`, needed wherever the profile has a `supply_chain` section, and of `ai_evaluation.py`. A skipped test is still rejected unless the approved requirement lists it in `allowed_skips` with a reason, and it is never counted as passed. The skills themselves are instructions that nothing enforces; `01-ai-governance/integrations/superpowers/README.md` lists which is which.

## Phase 0 record

Each result holds the requirement and task id, status, command, exit code, start time, details (including test counts and problems) and the log path. The record also holds the commit, a digest of the working tree excluding `verification/evidence/phase-0/`, tool versions, hashes of the artifacts, the state (`pre-commit` or `committed`), scope, limitations and `human_approval`, which the verifier always leaves empty.

### Before and after a commit

A record cannot contain the id of the commit that will include it, so it is tied to content. It names the commit it was made on and the digest of the files that were verified. It belongs to the current `HEAD` in two cases only:

- `HEAD` is the commit the record was made on, and the working tree still has the recorded digest.
- `HEAD` builds on that commit, its committed files give the recorded digest, and the evidence on disk is the evidence committed there.

So evidence made before a commit stays usable once exactly those files are committed, and in a full clone or after a merge that leaves the content unchanged. Any other change makes it stale. After an approved commit, `--state committed` reruns every criterion. The default state still fails as soon as a commit exists, so an unapproved commit is noticed.

### What `--check` does

It writes nothing and reports the record as unusable if any of these holds:

- the files, the commit or the criteria do not match, as above;
- the upstream snapshot or one of the three logs is missing, unlisted or altered;
- a result is not `PASS`, or is `PASS` with listed problems or a contradictory exit code;
- the unit test or fault injection log does not support the recorded counts, or the tests defined in `tests/` are not the number that ran;
- a check that depends only on files and history does not pass when repeated.

It does not rerun the unit tests or fault injection, and it does not contact GitHub. Files that Git ignores are not covered.

If the output or details of a check match a secret pattern, the check fails and the matched content is withheld from the log and the record.

## Secret scanning

The built-in scan covers the working tree, the index and every commit on a local ref, using a short pattern list. It is not comprehensive.

`--gitleaks PATH` also runs Gitleaks 8.30.1 (Linux x86-64) over the same files and the full history. The verifier runs only a binary whose SHA-256 it has pinned, first confirms that it finds a planted token, disables its network access where the system allows, and records redacted results under `secret_scan`. Without the option the record says `NOT_RUN`.

## Upstream evidence records

A registry entry may claim a status above `INVENTORIED`, or a verification result, only if `evidence` lists repository-relative JSON files such as:

```json
{
  "subject": "TEST-08",
  "supports": "CONFIGURED",
  "command": "the command that was run",
  "commit": "the full id of the commit that was verified",
  "timestamp": "2026-01-01T00:00:00Z",
  "exit_code": 0,
  "status": "PASS"
}
```

Statuses are steps: `RESEARCHED`, `PLANNED`, `CONFIGURED`, `INTEGRATED`, `VERIFIED`. An entry needs a `PASS` record whose `supports` names each step up to the one it claims. From `RESEARCHED` on, every assessment field needs a recorded finding under `assessment`. `BLOCKED` and `NOT_APPLICABLE` need a `status_reason`. In Phase 0 no entry may be above `INVENTORIED`.

`commit` must be a full commit id and `timestamp` an ISO 8601 date and time. A success claim may cite only `PASS` records. This is the minimum the validator accepts. Phases 1 to 3 should add tool version, test counts, scope and limitations, and generate these records from a runner.

## What this does not establish

- The verifier and the code under test share an author. This is not independent verification.
- Records are ordinary files. Anyone with write access can forge them, and the digest can be recomputed. They are not tamper-proof.
- An invented evidence record in the right format is accepted by the validator. Only an independent runner can rule that out.
- Wording digests show that a rule or criterion changed. They do not show that it is right, or that anyone follows it.
- No finding from a secret scanner is not proof that there is no secret.

The independent path is written but not in force: CI whose judge comes from the trusted revision, required owner review for changes to the verifier, criteria, required inventory and workflows, and results tied to a commit. GitHub runs it. What is missing is the [branch protection](../03-independent-enforcement/ci/branch-protection.md), an optional future configuration that only the owner can activate.
