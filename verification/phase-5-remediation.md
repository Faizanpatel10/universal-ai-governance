# Phase 5: remediation of the independent audit

Written by the agent that made the changes. It is a report, not an evidence record and not an independent verification. The status here is `REMEDIATED`, never "closed": closing a finding is up to the auditor, who retests.

- Audited commit: `ea7bd16b16825c952a6f06e279470c0da2286ed5`, the merge of Phase 4.
- Branch: `phase-5/audit-remediation`. Nothing was committed when this was written. The owner authorized the commit, the push and a pull request afterwards, on 2026-12-31. It was merged into `main` on 2027-01-01, see "Merge and post-merge verification".
- Every finding was reproduced on the audited commit first.
- In the outputs `P` is a throwaway project, `F` a disposable clone of the framework with these changes as a commit of its own, `DIR` the cache.

There were four rounds. After the first, the agent's own retest found H3, H4 and M2 still open: the tests of the first round passed, but other ways to the same defects worked. The second round corrects these three. An earlier version of this report called them remediated; that was wrong. After the second round a further retest by the agent found that H4 was still open: files of the project could answer in the place of the framework itself, not only of the test runner. The third round corrects that. The agent's next review found H4 open once more: two environment variables decide which program Python takes for itself, in spite of `-I -S`. An earlier version of this report said that nothing in a project could forge a verdict with these options; that was wrong. The fourth round corrects it. The sections are "H4, third round" and "H4, fourth round".

Repeat the regression tests:

```sh
python3 -m unittest discover -s tests -p 'test_*_regressions.py' -v
```

To see them fail, copy `tests/test_audit_regressions.py` and `tests/test_retest_regressions.py` into a checkout of the audited commit and run the same command there. They use only functions and commands that exist there. The tests that pass in both places are positive controls: things that worked before and must still work.

## Independent closure: outstanding

On 2026-12-31 the owner reported that Codex blocked the independent security retest. No verdict of that retest is recorded. **Final independent closure is outstanding: no finding below is closed, and the remediation has had no independent review.** The owner authorized the merge on 2027-01-01. The merge closes no finding.

## Closure matrix

| Finding | Status | Root cause | Changed | Regression tests (class) |
|---|---|---|---|---|
| H1 High | REMEDIATED | A predictable temporary name was opened without exclusivity and followed links | `safe_files.py` (new), `installer.py`, `agent_instructions.py`, `uag.py` | `H1Tests`, `test_safe_files.py` |
| H2 High | REMEDIATED | Fixed places in `.git` were taken for the framework's own and deleted whole | `installer.py`, `local_hook.py` | `H2Tests`, `H2HookTests` |
| H3 High | REMEDIATED in round 2 | "Nothing failed" was taken for "passed"; the tests that a requirement names were not compared with those that ran | `test_results.py`, `test_integrity.py`, `uag.py` | `H3Tests`, `RequiredTestTests`, `VerifyRequiredTests` |
| H4 High | REMEDIATED in round 4 | A record was judged by its text, whatever program had printed it; files of the project could take the place of the runner; a claim was accepted without a new run; the framework's own programs loaded modules from folders of the project, and started their tools with the Python that a variable named | `secure_start.py` (new), every program in `scripts/`, `project_launcher.py`, `local_hook.py`, the workflows, `isolated_runner.py` (new), `check_completion.py`, `spec_trace.py`, `test_integrity.py`, `live_validation.py`, `ai_evaluation.py`, `ci.py`, `uag.py` | `H4Tests`, `ForgedEvidenceTests`, `UnsupportedEvidenceTests`, `CommandTests`, `IsolatedRunnerTests`, `test_local_runtime.py`, `test_secure_start.py`, `test_local_hook.py` |
| H5 High | REMEDIATED | Only known bad conclusions closed the gate; a missing or unknown one did not | `ci_results.py`, `ci.py` | `H5Tests`, `H5HostedTests` |
| M1 Medium | REMEDIATED | Report paths were deleted and written without a look at what was there | `safe_files.py`, all scripts with `--report`, `check_completion.py`, `uag.py`, `ci.py` | `M1Tests`, `M1RecordTests` |
| M2 Medium | REMEDIATED in round 2 | The kept state had contents only: no modes, directories or settings, and was checked file by file while restoring; it was discarded without a look at whether everything was back | `installer.py`, `safe_files.py` | `M2Tests`, `KilledTests`, `test_uag.py` |
| M3 Medium | REMEDIATED | Counts were taken from the summary; the single results were not compared | `check_completion.py`, `ci_results.py` | `M3Tests` |
| M4 Medium | REMEDIATED | The failing run was believed because its log said FAILED | `check_completion.py` | `M4Tests` |
| M5 Medium | REMEDIATED | Each entry point checked its own part of the profile, and none looked for unknown fields | `safe_documents.py`, `workflow_profile.py`, `enforcement_results.py`, `installer.py` | `M5Tests` |
| M6 Medium | REMEDIATED | The registry was checked for form, never against the lock files | `validate_inventory.py` | `M6Tests` |
| L1 Low | REMEDIATED | Status text was not updated after the merge and the hosted runs | `docs/`, `governance/RULES.md`, `verification/README.md` and others | none; checked by reading, see below |

All scripts are in `scripts/`, all tests in `tests/`.

## Filesystem: H1, H2, M1, M2

**H1.** `safe_files.py` opens a directory step by step from the project's root without following links and keeps it open. A file is written to a new random name, created exclusively, given its permissions before its content, and moved into place only if the directory is still the one that was opened and the old content is still the expected one. Links, hard links and things that are no file are refused, also when planning, restoring and rolling back.

```
$ ln -s MARKER P/.AGENTS.md.uag-new; python3 F/scripts/uag.py --project P install --write
DONE. 'rollback' undoes it as long as these files stay as they are.          exit 0
marker before mode 664 inode 261092 'owner marker'
marker after  mode 664 inode 261092 'owner marker'        AGENTS.md is a file of its own
```

**H2.** Each action has a directory of its own, `.git/uag-previous/{open|done}-NUMBER-RANDOM/`, with a list of what is in it. Only listed files are removed, and directories only when empty. The hook owns two files in `.git/uag`, recognised by their content.

```
$ python3 F/scripts/uag.py --project P install --write ; ... rollback --write     exit 0, 0
.AGENTS.md.uag-new, .git/uag-previous/owner.txt, .git/uag-previous-new/owner.txt: same inode, 'mine'
$ python3 F/scripts/local_hook.py install --project P ; ... remove                exit 0, 0
earlier hook: mode 755, unchanged        .git/uag/owner.txt: same inode, 'mine'
```

**M1.** A relative report path lies inside the project, never in `.git`; an absolute one is a place the caller chose. What is there is replaced only if it is recognised as an earlier report. It is removed before the check starts, and the new one appears whole or not at all, so an old result cannot be taken for a new one.

```
$ python3 governance/uag.py verify --reports .                                    exit 1
E_REPORT: nothing was run: tests-python.json exists and is no report of this framework
$ python3 governance/uag.py run test_integrity tests --report ../unrelated.txt    exit 2
E_REPORT: ../unrelated.txt: a report is a file inside the project, or an absolute path
$ ... --report mine.txt --cache EMPTY                                             exit 2
E_REPORT: mine.txt exists and is no report of this framework; name another file, or move it away
$ ... --report link/r.xml                                                         exit 2
E_REPORT: link is a link or not a directory
$ python3 F/scripts/check_completion.py run ... --results pytest-junit:records/x.xml -- false    exit 2, records/x.xml unchanged
```

**M2.** The kept state holds contents, permissions, the directories made and removed, the settings before and after, and a digest over all of it. It is checked whole before anything is changed, and stays until everything is back. An interrupted action is reported by `check`; `rollback --write` ends it.

Second round. The setting `uag.home` is changed in steps that Git makes whole or not at all, and each state between them is recognised, so a rollback works after a kill at any of them. A setting that somebody changed since is a conflict, and nothing is changed. The kept state is discarded only after contents, permissions, directories and settings were compared with it. Temporary files carry the number of their action, and only those are removed. A second action in the same clone is refused with `E_BUSY`. `KilledTests` kills the process for real at each step.

```
uag.home before install 'owner-local-value', after rollback 'owner-local-value'
empty directories governance/instructions and .agents/rules: still there
AGENTS.md with mode 600: uninstall, rollback: mode 600
$ python3 F/scripts/uag.py --project P rollback --write       (after cutting the manifest)    exit 1
E_KEPT_STATE: the kept state in .git/uag-previous/done-... is incomplete or was altered, so nothing was changed; ...
```

**Left.** Whoever can write to the project at the same time as the same user can still win a race between the last comparison and the move. The change then goes to the directory that was opened, never through a link to another place. A file that looks exactly like a report of the framework is taken for one. Hard links are refused even where they would be harmless. A state kept by the audited version is named, but not used. If Git itself is killed while it writes, its `config.lock` can stay; it is reported and left alone, because it cannot be told from the lock of another Git. A kill right after the directory for the kept state was made can leave it there, empty.

## Verification and evidence: H3, H4, H5, M3, M4

**H3.** A suite passes only if at least one test passed, none failed, none is expected to fail, and none was skipped. An optional test may be skipped if `requirements.json` names it with a reason. Run through the launcher, with the real runners:

| Suite | pytest | Mocha | `dotnet test` |
|---|---|---|---|
| passing and skipped | FAIL, exit 1 | FAIL, exit 1 | FAIL, exit 1 |
| all skipped | FAIL, exit 1 | FAIL, exit 1 | FAIL, exit 1 |
| no test | FAIL, exit 1 | FAIL, exit 1 | FAIL, exit 1 |
| expected failure only | FAIL, exit 1 | the runner has none | the runner has none |
| valid | PASS, exit 0 | PASS, exit 0 | PASS, exit 0 |

```
FAIL tests: ran=2, failures=0, errors=0, skipped=1, expected_failures=0, unexpected_successes=0
  E_TESTS_NOT_RUN: test_a::test_pending was skipped, and requirements.json allows no skip of it
```

Second round. Every test in `required_tests` must have been executed and passed in the run that is judged; a missing, removed, deselected or renamed one is `E_REQUIRED_TEST`. Mocha gets its flags in both spellings, because a project's own file can otherwise switch them off again, and `.only` is `E_FOCUSED`. pytest's options that run nothing are refused. A test marked `xfail` that passes is reported by pytest as an ordinary pass; it now counts as failed, with `strict=False` too. A .NET project is built and its assembly tested, so filters and targets in the project file have no effect. `uag.py verify` has a line of its own for this, `required tests`, over all selected checks.

```
conftest.py, deselect or -k removes a required test    exit 1   E_REQUIRED_TEST: SPLIT-1: tests.test_splitbill::test_ten_euros_between_three was not executed: ...
it.only, also with "forbidOnly": false                 exit 1   E_FOCUSED: a test or suite is marked .only, so the others would not run
required test removed from the .NET project            exit 1   E_REQUIRED_TEST: FEE-1: LateFees.Tests.LateFeeTests.Nothing_is_due_within_three_days ...
```

**H4.** A command supports a claim only if it is `python3 -m unittest` or one of the framework's own tools. Any other command is recorded as an observation. That alone was not enough, as the retest showed: a file `unittest.py` or `pytest.py` in the project, or an interpreter inside it, took the runner's place.

Second round:

- Records are history. `check` judges them, then runs everything the claim cites again on a copy of today's files, and the new report decides. Only then it prints `ACCEPTED`; `spec_trace.py` needs the same for `TRACED`.
- What cannot be run again, for example because a tool is missing, is `BLOCKED`, exit 2. `--recorded` stops after the records and prints `CONSISTENT`, exit 3, which accepts nothing.
- The new run uses the framework's interpreter, a clean environment and the pinned tools. `isolated_runner.py` loads unittest or pytest before the project's folder is on the import path and checks where each module came from.
- The CI check `evidence` runs every claim again in the sandbox: `unittest`, pytest, Mocha and .NET, the mutation, property and API tools, and enforcement. A claim that rests on a check that CI does not run is `BLOCKED`. The first full run showed that the sandbox did not find Node.js, so Mocha was `BLOCKED` there; that is corrected, with a test.

```
$ python3 F/scripts/check_completion.py run ... --out green-DEMO-1 -- cat recorded-output.txt    exit 0
kept as an observation, which supports no claim: 'cat' is no authorized test runner
$ python3 F/scripts/check_completion.py check ... claims/DEMO-1.json                             exit 1
E_OBSERVATION: records/green-DEMO-1.json: 'cat' is no authorized test runner
$ ... check ...                (a result added to the record by hand)                             exit 1
E_CONTRADICTION: records/green-DEMO-1.json: the recorded results of single tests differ from the log
```

Second round, with an implementation that is broken on purpose:

```
the project's own unittest.py replays the log     check: exit 1   E_NOT_REPRODUCED: records/green-DEMO-1.json: run again now, it exited 1; differs from the record: ...
.venv/bin/python3 of the project replays it       check: exit 1   E_OBSERVATION: ... is a file of the project, not the interpreter that runs this framework
an old pytest report from a foreign program       check: exit 2 without the pinned tools (BLOCKED), exit 1 with them (E_NOT_REPRODUCED)
records of .NET tests that no longer hold         CI:    exit 1   E_NOT_REPRODUCED: records/tests-FEE-1.json: run again now, it exited 1; ...
```

A missing implementation and a failing suite are rejected. The claims of all samples in `examples/` are accepted after a new run, on a computer that has the pinned tools and, for one, Docker.

**H4, third round.** Python searches folders for modules before its own library, and the framework had not switched that off for itself. Reproduced on the second round's version, with a broken implementation in each case:

| File of the project | How the framework was started | Answer |
|---|---|---|
| `governance/subprocess.py` or `pathlib.py`, beside the launcher | `python3 governance/uag.py verify`, nothing else set | forged `PASS` |
| `unittest.py` at the top of a candidate | the CI check `tests`, at GitHub too | forged `PASS` |
| `pre_commit.py` | the installed commit hook | commit accepted |
| `json.py` | `PYTHONPATH=.`, or an empty entry as in `:/opt/x` | forged `ACCEPTED` |
| `sitecustomize.py` | the same | forged `ACCEPTED` |

The first two need no setting of the caller at all.

- `secure_start.py` is called by every program before any other import. It removes the `PYTHON*` variables, except the one that keeps Python from writing its cache, and starts the program again with `-I -S` if it was started without them. An interpreter from a virtual environment inside the project is replaced by the one it links to.
- The launcher does the same by itself, before it imports anything that is not already loaded. The optional command `uag`, the entry of the commit hook and the workflows name `-I -S`, and so does each program that starts another.
- The hook that pre-commit writes contains `-mpre_commit`, which looks in the project first. `local_hook.py` adds `-I` to that one line, refuses a hook that looks different, and `status` reports a hook without it.
- The check `tests` uses `isolated_runner.py`, as claims already did.
- `verify_phase*.py` and `verify_remediation.py` are unchanged, as they must be, and do not isolate themselves. `python3 -I -S scripts/secure_start.py verify_phase4 --check` starts them in the secure way.

**Left.** With `python3 -I -S` none of these files is loaded, unless a variable of the fourth round is set. Without these options:

- What the caller's Python runs before the first line of a program cannot be prevented from inside it: `sitecustomize.py`, `usercustomize.py` and what Python itself loads to start (here `encodings`, `importlib` and `types`) in a folder on `PYTHONPATH`, and the start-up files of an active `.venv`. They can print anything, and a verdict from such a start is worth nothing.
- A `python3`, `git` or `node` on `PATH`, or a library in `LD_PRELOAD`, that belongs to the project is the caller's choice. The framework refuses some of these, not all.
- `governance/uag.py` is a file of the project. Whoever edits it decides what it prints. For a project that is not trusted, start `scripts/uag.py --project` from the framework's own checkout.
- An existing hook or command `uag` stays as it was until it is installed again, and an existing launcher until `upgrade`.
- pytest loads some modules late, after the project's folder is on its path. A `csv.py` of the project is then run in the runner's process, as a `conftest.py` is. In the attacks this ended as `BLOCKED`.
- The tests still run together with the project's code, as described under "the trust boundary" below.

**H4, fourth round.** `PYTHONEXECUTABLE` and `__PYVENV_LAUNCHER__` set `sys.executable` even with `-I`, on Python 3.14 and 3.11. The framework started its tools with that. Reproduced on the third round's version, always with `python3 -I -S` and faulty code:

| What was started | With one of the variables set |
|---|---|
| The launcher and `uag.py verify` | forged `PASS` |
| `check_completion.py check` with a forged record that fits today's files; the variable names a program outside the project, or one inside by a relative path or through `/proc/self/cwd` | `ACCEPTED`: the new run was done by the named program |
| `local_hook.py install`, and later commits without the variable | the hook had kept the named program and accepted a forbidden call; `status` printed `INSTALLED` |
| `ci.py check --check enforcement`, on the owner's computer | forged `PASS` |

At GitHub no way was found for a candidate to set these variables: the workflows set neither, and a changed workflow is reported. That was read, not run.

Two more defects belonged to the third round itself. A program started through a symbolic link looked for `secure_start.py` beside the link: it crashed, or loaded a file of the project with that name. The audited version had not done that. And the guide told people to upgrade with the old launcher, which a file of the project could still replace.

- `secure_start.running()` reads the program from `/proc/self/exe`. `trusted()` uses `sys.executable` only if it is that program. Every place that starts a Python uses it. If one of the two variables is set, a program starts itself again from the kernel's path without it. Without `/proc` it prints `BLOCKED` in that case. The launcher does the same by itself.
- `unwanted()` is the one list of variables that are taken out: at the start, and for the tools and tests that are started.
- An interpreter that the project holds is replaced by what it links to, under any name of the folder. One that is a file of the project runs no test and installs no hook.
- Every program follows links before it looks for `secure_start.py`.
- The hook and the command `uag` unset both variables in the shell, before Python starts. `status` compares the interpreter, the settings and the text of the hook with what `install` writes now. Without `--cache` it is `BLOCKED`, no longer `INSTALLED`.
- `docs/GETTING_STARTED.md` upgrades with the framework's own `scripts/uag.py --project`. A test does that among hostile files, from the launcher of the Phase 4 merge, and rolls it back.

**Left, also with `python3 -I -S`.** If one of the two variables names a program beside which lies a complete library made for this purpose, Python loads that library before the first line of any program. It can print anything, and nothing inside the framework can prevent it. Reproduced. Where others may have set variables, start with `env -u PYTHONEXECUTABLE -u __PYVENV_LAUNCHER__ python3 -I -S`; the hook and `uag` do so. The hook is a Bash script and follows `PATH`, `BASH_ENV` and `LD_PRELOAD`; whoever can write in `.git` can change it, and `status` helps only if somebody runs it. Systems without `/proc` were not tested.

**H5.** Every required check needs the explicit conclusion `success`.

```
{'*': 'success'}                                             PASS
three checks, each 'success'                                 PASS
{}                                                           BLOCKED E_JOB_UNCONFIRMED
one of three left out                                        BLOCKED E_JOB_UNCONFIRMED
'missing', null, 'in_progress'                               BLOCKED E_JOB_UNCONFIRMED
'cancelled'                                                  BLOCKED E_CHECK_CANCELLED
'skipped'                                                    FAIL    E_CHECK_SKIPPED
'failure' with a passing artifact                            FAIL    E_CONTRADICTION
artifact missing                                             BLOCKED E_CHECK_MISSING
```

**M3.** Each listed result, the summary and the exit code must agree; a test listed twice or a second summary is refused.

```
a row "FAIL" above "OK":   the summary says failures=0, the log lists 1; 1 tests did not pass
```

**M4.** The failing run needs an authorized runner, a non-zero exit code that fits its log, real times that end before the passing run starts, and the failure of the test that the requirement names.

```
E_NO_FAILING_FIRST: records/red-DEMO-1.json: log says FAILED but the exit code is 0
E_NO_FAILING_FIRST: records/red-DEMO-1.json: exit code 0 is not that of a failing run
```

**Checks that CI cannot run.** The samples `examples/integration-validation/service` (Docker) and `web` (Chromium) rest on checks that CI does not give untrusted code the means for. The audited version passed their claims in CI without a run; the second round made them `BLOCKED`, and the gate with them. On 2026-12-31 the owner approved a narrow change of `governance/ci-policy.json` instead:

- `local_only` names these two samples, each with its one check. They stay in `projects`: profile, traceability, records and reports are judged as before. Every other project keeps the old rule.
- The result, the verdict and the commit status say `LOCAL_ONLY` and `NOT_RUN`. The gate refuses a result that leaves this out or says anything else, and the policy of the trusted revision decides, not the candidate's.
- A record now holds a digest of the programs and pinned versions of the framework that ran it. A change of these or of the sample gives `E_STALE` and fails `evidence`. The digest is taken from the candidate, so a pull request that changes `live_validation.py` without a new local run fails.
- `ci.py runtime` runs both checks for real. A release needs its `PASS` for the exact commit. It refuses to run at GitHub and on files that are not committed. Nothing enforces this step.
- Adding to `local_only` or `not_in_ci` is reported as a weaker policy and needs an owner's approval.

Both samples were run and recorded again; the older records stay beside the new ones. The policy is read from the trusted revision, so the change took effect at GitHub only with the merge.

```
$ python3 F/scripts/ci.py check --check evidence --base F --candidate F ...                      exit 0
  LOCAL_ONLY examples/integration-validation/service: STOCK-1: runtime verification NOT_RUN; only its records and settings were checked. ...
  LOCAL_ONLY examples/integration-validation/web: SEATS-1: runtime verification NOT_RUN; only its records and settings were checked. ...
```

**Left: the trust boundary.**

- The tests belong to the project. Whoever writes them, their configuration or `requirements.json` decides what a pass means. A fresh run shows that these tests pass on these files, not that they are good.
- Tests, `conftest.py` and packages in `.venv` run in the runner's own process. Code written to deceive can report results of tests that did nothing. The runner is protected from being replaced, not from what it is given to run.
- The failing run of a `red_green` requirement stays a record: the code it ran on no longer exists.
- A forged record with a matching log is still `CONSISTENT`. It can no longer make a claim `ACCEPTED`. `enforce.py` and the statuses that `ai_evaluation.py` compares go by the records, because they run no code of the project or decide nothing alone.
- Someone who can change the scripts can change the answer. Only GitHub with branch protection could prevent that, and P3B-AC17 stays `NOT_RUN`, deferred by the owner.
- Inside a run at GitHub the gate job gets one conclusion for all jobs. The verdict on the finished run reads each job. The changed verdict was tested with a stand-in for GitHub's API and has not run at GitHub.

## Configuration and registry: M5, M6

**M5.** One description of the whole profile, used by install, check, fetch, verify and every tool that is run directly. A rules-only profile and a selection of single sections stay valid.

```
unknown field ai_evaluation.unexpected                                             exit 1
unknown field testing.toolz                                                        exit 1
'testing' selects nothing; name a language or a tool, or leave the section out     exit 1
'enforcment' is not a section                                                      exit 1
```

**M6.** Each registry entry is compared with the lock file that pins it.

```
unchanged            VALID                                                                         exit 0
wrong version        E_LOCK_VERSION: GOV-01: the version pin says wrong-version, the lock v7.1.0    exit 1
other commit         E_LOCK_COMMIT: GOV-01: the version pin names commit 0000..., the lock 5229...  exit 1
other license        E_LOCK_LICENSE: GOV-01: license Apache-2.0, the lock says MIT                  exit 1
no evidence          E_EVIDENCE_REQUIRED: GOV-01: ...                                               exit 1
```

**Left.** A profile with a field of its own, which was ignored until now, is refused after an upgrade. That registry and lock agree does not show that both are right; `upstreams.py verify` compares the lock with the files fetched. In a pin on a package registry, as for GOV-03, version and commit are compared, but not the name of the package.

## Documentation: L1

Corrected: Phase 4 is merged; the workflows run at GitHub, and P3B-AC16 is `PASS`; P3B-AC17 stays `NOT_RUN`, deferred by the owner. In `governance/RULES.md` one sentence of the introduction changed and no rule; the recorded digests of the rules still match. Evidence records were not touched.

Session recovery was retested in a clean checkout with a new Claude Code session that had read-only tools and no memory. From the files and Git alone it named the Phase 4 merge and pull request 12, Phase 5 as the active phase with the auditor's retest open, P3B-AC16 as `PASS`, P3B-AC17 as `NOT_RUN` and deferred, and the next steps.

It also found statements that the first correction had missed. Two were corrected (`03-independent-enforcement/ci/branch-protection.md`, and one gap in the project state). Two were left on purpose:

- A note in `governance/upstream-registry.json` says that GitHub has run no job of this repository. It is dated 2026-12-30, was true then, and the registry was not to be changed.
- The notes in `verification/acceptance/phase-3a.json` and `phase-3b.json` speak of "the approved Phase 3 criteria". No approval of the five roadmap criteria is recorded, so that is unsupported. The roadmap and the project state now say so. The two files were not edited, because that folder changes only by the owner's decision, and no approval was added anywhere.

## Changes to files of earlier phases

`verification/phase-5-changes.json` lists every file that differs from the audited commit apart from prose, with its hash before and after and the reason. `tests/test_phase5_changes.py` refuses any other difference, a further change of a listed file and an edit of the list. This replaces what the first round had lost: it had moved Phase 3B's rule to a copy of its own merge, and nothing guarded the present files. The verifiers, criteria, recorded digests and evidence of earlier phases are unchanged. The list says what changed, not that somebody approved it, and whoever can edit both files can change it.

One control was changed: `governance/ci-policy.json` gives the check `evidence` 30 instead of 10 minutes, because it now runs the tools, and has the new section `local_only` described above, which the owner approved on 2026-12-31.

## Existing tests that were changed

These judge the work, so the owner should review them. None was deleted, skipped or disabled.

| File | Change | Why |
|---|---|---|
| `test_uag.py` | The message for a wrong profile is the common one. The test of a hook without its framework puts the hook's file there, not only an empty directory | M5; an empty directory is no longer taken for the hook (H2). A stand-in takes the arguments of the changed function; new tests cover recovery (M2) |
| `test_safe_documents.py` | The place in one message has its full path | M5 |
| `test_enforcement_results.py` | `exceptions` that is no list is refused as a wrong profile, with another code | M5 |
| `test_inventory_validator.py` | The valid case of the command line uses the real registry | M6: a made-up registry matches no lock |
| `test_live_validation.py`, `test_integrity_tools.py` | The "earlier report" is a real report instead of any text | M1: any text is kept now. The second adds tests of how the runners start and of the unexpected pass |
| `test_completion_gate.py` | A fixture that skips a test changes the single result too, not only the count. The cases that judge records now ask for `CONSISTENT`, and also that `check` does not accept them without tools; new tests cover the new run. Container and browser records get today's digest of their programs, so that this does not hide another problem | M3, H4 |
| `test_verify_phase3b.py` | Phase 3B's file rule is tested on a copy that holds exactly its merge, with the same assertions | The audit asked for changes to files that this rule guards. `test_phase5_changes.py` guards the present ones |
| `test_spec_trace.py`, `test_ci.py` | A new test each: blocked evidence; Node.js in the sandbox. No existing test changed | H4 |
| `test_uag.py`, `test_local_hook.py`, third round | Three assertions and one compare the command that starts a tool; they now expect `-I -S` before it. The stand-in for pre-commit writes the line that the real one writes | H4 |
| `test_integrity_tools.py`, `test_secure_start.py`, `test_local_hook.py`, fourth round | Tests of the second and third round. An empty file named as the interpreter is now ignored in favour of the program that runs, and only one that really runs blocks. Any link inside the project is resolved, not only that of a virtual environment. The expected start lines of the hook have the new form, and its command always has `-B`. The hook's stand-in gets a `python` in the cache | H4 |
| `test_secure_start.py`, after the first run at GitHub | The expected start block has the new line, and the workflow lines must have `-B`. New tests cover how the workflows start `ci.py` and that a start writes no cache | H4 |
| `test_verify_phase4.py`, third round | One test reads the guide without `-I -S`, because the unchanged verifier of Phase 4 finds commands only in the form `python3 ...uag.py`. Every command of the guide is still checked | H4 |
| `fault_inject.py` | Entries whose code changed were adapted, two that became the same were merged, and one was added for each new safeguard | Otherwise they would match nothing |

## Checks run

On the owner's computer, on 2026-12-31, on disposable clones that hold these files as one commit. The rows marked * were run before the third round, those marked ** after the third and before the fourth; neither was repeated, because the later rounds did not touch what they check, or a test in the suite covers it. All others were run on the present programs:

| Check | Result |
|---|---|
| Reproduction of all twelve findings on the audited commit ** | all reproduced |
| The same script on the changed files ** | none reproduced |
| `test_audit_regressions.py` on the audited commit * | fails, except the positive controls |
| `test_retest_regressions.py` on the audited commit and on the first round's version * | fails on both, except two positive controls |
| Both on the changed files | pass |
| The attacks of the retest: replaced runners, replayed and edited records, deselected, focused and removed tests, dry runs, own .NET targets, unexpected passes in pytest | none accepted |
| Installation, uninstallation and rollback, killed before each operation that changes a file or a setting, and then rolled back ** | the earlier state each time |
| `test_secure_start.py` on the second round's version, with stand-ins for functions it did not have ** | fails |
| A broken project with every module name of Python's library planted in turn, `PYTHONPATH=.`, `check_completion.py` ** | with `-I -S` and with `-I`: always rejected. Without: forged for `encodings`, `importlib`, `types`, `sitecustomize`, `usercustomize`, the limit named above; rejected for all others |
| All those names at once, for the launcher, `uag.py` and `check_completion.py`, with twelve values of `PYTHONPATH`, started with `-I -S` ** | no pass |
| CI's `tests` on a candidate whose `unittest.py` replays a passing log ** | the real suite runs, FAIL; the second round's version printed PASS |
| The real hook of pre-commit with `pre_commit.py` and `json.py` in the project ** | commit refused; the second round's version let it pass. Correction: an earlier version of this row named a forbidden call as the reason. The commit was refused because of a claim with an outdated record; the call that was staged, `eval`, is in no rule |
| `upstreams.py fetch` of one Python tool into an empty cache ** | verified |
| `test_secure_start.py` and `test_local_hook.py` on the third round's version | fail on each reproduced route by an assertion; the tests of functions it does not have end with an error. The test of the upgrade passes there too: it shows that the described way works |
| The reproduced attacks of the fourth round: `PYTHONEXECUTABLE` and `__PYVENV_LAUNCHER__` with an absolute and a relative path, `/proc/self/cwd` and a program outside the project, against `check_completion.py` with a forged record; the first also against the launcher, `uag.py`, `local_hook.py` and `ci.py` | none accepted; without the variables the same results |
| The real hook, installed while the variable is set, and a call with `shell=True`, which a rule forbids | commit refused with `python-command`; without the call it is accepted |
| The upgrade as `docs/GETTING_STARTED.md` describes it, among hostile files and variables, from the audited and from the third round's version, with the command `uag` and the real hook | done; the old hook is reported before, the forbidden call refused after it, and the rollback works |
| A variable that names a program with a complete made-up library, `python3 -I -S` | forged output: the limit named above. With `env -u ...`, through `uag` and through the hook: not |
| All unit tests | pass |
| `fault_inject.py --since ea7bd16...` | every selected fault detected, in one run. An earlier run had missed four and could not decide one, because the new run of the tests hid that a check of the records was off; the tests were tightened |
| Phase 4 checks `clean_install`, `existing_project`, `global_separate`, `upgrade_rollback`, `working_project`, `configuration` | PASS each; run with `verify_phase4.py --only`, which writes no evidence |
| `verify_phase4.py --check` in a clean clone of the Phase 4 merge * | evidence usable |
| All sample claims, run again: in CI's sandbox, and those of `service` and `web` with `ci.py runtime`, Docker and Chromium | accepted; the runs left no container or volume behind |
| `ci.py runtime` with GitHub's variable set ** | BLOCKED, `NOT_RUN at GitHub` |
| TEST-12, Testcontainers with a real PostgreSQL server | PASS; containers removed |
| ENF-16, act *, success and failure workflow | PASS, exit 0; FAIL, exit 1 |
| ENF-20, Trivy *, `urllib3==1.24.1` and `flask==3.1.3` | FAIL with CVE-2019-11324, exit 1; PASS, exit 0 |
| The nine checks of `ci.py` and the gate, with the new policy as the trusted one | PASS each, and two lines `LOCAL_ONLY`, `NOT_RUN` |
| The same against the audited commit, whose policy has no `local_only` * | eight PASS; `evidence` BLOCKED for the two samples; the gate FAIL, because the owner has not approved the changed protected files |
| `changes` against the audited commit ** | names both samples as a weaker policy that needs an owner's approval |
| `evidence` on a candidate that changes `live_validation.py` without a new local run ** | FAIL, `E_STALE` for both samples |
| The same check `evidence` on a candidate with broken .NET code and matching forged records ** | FAIL, `E_NOT_REPRODUCED`; the first round's version had passed it |

Known, not changed because it is outside H4: `VerdictTests` in `tests/test_ci.py`, from Phase 4, can fail now and then with "an artifact is not the one GitHub recorded". Its stand-in for GitHub packs the same ZIP file twice, and the two differ if the clock passes a two-second step in between. It happened once in the last runs, and every time with a clock that was moved on purpose. The checked program refuses the file, as it should.

Not run, and not claimed:

- `verify_phase4.py` as a whole: `NOT_RUN`. It cannot pass here, because it requires the Phase 4 branch, unchanged controls and a guide whose commands lack `-I -S`.
- GitHub's run of the changed workflow programs: `NOT_RUN`. Nothing had been pushed when the checks above were made, and the pull request of this branch ran those of `main`. The changed programs ran there after the merge, see "Merge and post-merge verification".
- P3B-AC17, branch protection: `NOT_RUN`, deferred by the owner.
- Other platforms than Linux x86-64: `NOT_RUN`.
- Systems without `/proc`: `NOT_RUN`. That they print `BLOCKED` is tested with a stand-in only.
- The auditor's retest: blocked, so there is no independent result. The owner reported a review of the protected changes before the merge; no review of the adapted tests is recorded.

## Found while committing, and corrected

Found on 2026-12-31, before the commit, after the four rounds. It was committed as it was, and GitHub's first run of pull request 13 showed it: `plan` and `gate` failed, no check ran, and the verdict from `main` was `BLOCKED`. The owner authorized the correction on 2027-01-01.

**GitHub could not run the checks.** The workflow comes from the pull request, the programs from the trusted revision, here the audited commit. The workflow started them with `python3 -I -S`. `-I` keeps Python from putting a program's folder on the import path. The changed programs add it themselves; the audited ones do not.

```
$ python3 -I -S framework/scripts/ci.py plan --base base      (framework: the audited commit)
ModuleNotFoundError: No module named 'ci_results'                                    exit 1
```

**The start now.** Each step of `uag-checks.yml` runs `python3 -I -S -B -c CODE framework/scripts/ci.py ...`, with this code:

```python
import os, runpy, sys; program = os.path.realpath(sys.argv[1]); sys.argv = [program, *sys.argv[2:]]; sys.path.insert(0, os.path.dirname(program)); runpy.run_path(program, run_name="__main__")
```

`-I` and `-S` stay. The code does what `secure_start.py` does for a program that does not isolate itself: it adds the program's own folder, of the trusted revision, to the import path, and nothing else. The changed programs add that folder themselves, so they get no other import path than before. `-E -s -S`, proposed first, was not used: it leaves out `-P` and is weaker than `-I`. The code stands in each step in full, because `python3 -c` with an empty variable would run nothing and exit with 0.

`WorkflowStartTests` in `tests/test_secure_start.py`: with hostile modules in the folder that the step runs in and in `PYTHONPATH`, the import path is that of `-I -S` with exactly the program's folder in front, and no cache is written. The audited commit's programs, which fail without the code, and the present ones both start. Entries in `fault_inject.py` show that these tests notice a removed safeguard.

**No bytecode caches.** `-I` also ignores `PYTHONDONTWRITEBYTECODE`, so `python3 -I -S` wrote `scripts/__pycache__`, and a checkout that ran its own programs counted as unclean. A cache is written on import, so each of the 21 programs now switches it off before its first import of the framework, `secure_start.py` does so for the programs it starts, and the workflows pass `-B`. `python3 -m unittest`, started by hand, still writes caches, as Python does.

This made the two runtime records stale. Both checks were recorded again; the earlier records stay.

**What GitHub's run of pull request 13 does and does not show.** It runs the programs and the policy of `main`, and the code of this branch only as the candidate, in its tests. The changed programs judge at GitHub only after a merge. Their steps were run locally before it, see the pull request.

## Merge and post-merge verification

Pull request 13 was merged on 2027-01-01 with a merge commit, `8bda044b1989c0c70a2808ab6ffcbdf64f0183b8`. Its parents are `ea7bd16` and `bae4afe`, and its files are exactly those of `bae4afe`. The branch is kept.

Before the merge, all nine checks of `bae4afe` passed at GitHub. `checks / gate` was red for protected files without approval (run 53122853923), and `uag/verdict` for those and the changed workflow (run 53123106186). The owner reported having reviewed the protected changes. GitHub records no review, and the agent added no review, approval or status.

| What | Trusted revision | Result |
|---|---|---|
| GitHub run 53123635713, the push to `main` | `ea7bd16`, the previous `main` | the nine checks passed; `gate` FAIL: protected files without approval. Left as it is |
| GitHub run 53123967859, started by hand (`workflow_dispatch`) | `8bda044` itself | the nine checks and `gate` passed; `evidence` ran the claims again; `service` and `web` `LOCAL_ONLY`, `NOT_RUN` |
| `ci.py runtime` on a fresh clone of `8bda044` from GitHub | `8bda044` | PASS: containers and browser; the clone stayed clean |
| `enforce.py run` and `supply_chain.py run` on `8bda044` | | PASS, with the exceptions that existed |

In the run started by hand nothing differs from the trusted revision. Its green `gate` approves nothing, verifies nothing independently and does not replace the red one of the push. The verdict workflow runs for pull requests only and was skipped for both runs. The first pull request judged by its new form is the one that adds this section, and its result is recorded there.

Still open: final independent closure, so no finding is closed, and P3B-AC17, `NOT_RUN`, deferred by the owner. These results are the implementing agent's report, not an evidence record; the local logs are not in the repository.

## For the auditor

The remediation is merged into `main` as `8bda044`. In a disposable clone of that commit:

```sh
python3 -m unittest discover -s tests -p test_secure_start.py -v     # start, interpreter, links, launcher, upgrade
python3 -m unittest discover -s tests -p test_local_hook.py -v       # the hook and what status notices
PYTHONEXECUTABLE=/path/to/fake python3 -I -S scripts/uag.py --project P verify    # P has a failing test
python3 -I -S scripts/fault_inject.py --since ea7bd16b16825c952a6f06e279470c0da2286ed5
```

Worth an attack of its own: other ways to change `sys.executable` or the library that Python loads; the comparison in `local_hook.py status`; an upgrade from an older installation. The verdicts in this report are the implementing agent's; none of them closes a finding.
