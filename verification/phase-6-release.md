# Phase 6: release preparation for the first public preview

Written by the implementing agent on 2027-01-01. It is a report: not an evidence record, not an independent verification, and not a certification. The owner approved committing the work on 2027-01-01; that is not an independent review.

**Preview `0.1.0-preview.1` is prepared, not released.** It was merged into `main` on 2027-01-01 as `e73422c7bcad4138188f8eca7138f469f38d4a29` (pull request 16). At that commit nothing was tagged or published. The owner has approved the experimental preview with the documented outstanding criteria and limitations, and has not yet authorized a tag or publication. Phase 6 is not complete: see the criteria below. Unless they say otherwise, the sections below describe the work before that merge.

## Baseline and candidate

- Branch `phase-6/release-preparation`, from `main` at `240b780d9b1f26f6af973208274b2269911c2b8a`.
- Committed as `fa1c867` and merged as `e73422c`.
- No program under `scripts/`, no policy, rule, pin, workflow, acceptance criterion or evidence record was changed. One test was changed: the guard of documented changes.
- The checks below ran on trial commits in throwaway clones that held exactly the working tree. The commit is checked again after it exists; those results cannot be in this file, are reported to the owner, and are kept in the folder `commit/` beside the logs.

## What was asked, and where it is

| Asked | Where | State |
|---|---|---|
| Prepare for reusable open-source distribution | `README.md`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `docs/RELEASING.md` | written, not released |
| README, installation, examples, configuration, agents | `README.md`, `docs/GETTING_STARTED.md`, `docs/EXAMPLES.md`, `docs/CONFIGURATION.md` | written. Of the agents, only Claude Code's loading of the files is tested |
| All 21 integrations through this repository | `docs/INTEGRATIONS.md` | all 21 pins are in the tool cache and unaltered. None has the status `VERIFIED` |
| How to add integrations | `docs/INTEGRATIONS.md`, "Adding an integration" | written; there is no plug-in interface, and the inventory of 21 changes only with the owner's approval |
| Licensing, attribution, release documentation | `THIRD_PARTY_NOTICES.md`, `docs/RELEASING.md` | declared licenses reviewed; license texts not |
| Correct outdated statements | `docs/PROJECT_STATE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `README.md` | done |
| Change guard on the authorized baseline | `tests/test_phase5_changes.py`, `verification/phase-6-changes.json` | done, see below |
| Install, use and removal from a clean project | below | done, with the limits named |
| Release-candidate checks with local runtime verification | below | see the table |
| Limitations | `docs/LIMITATIONS.md` | written |

## The change guard

- Before, it compared with the Phase 4 merge `ea7bd16` and left out, by prefix: `docs/`, the remediation report, `verification/README.md`, `README.md`, its list and itself.
- Now it compares with `240b780` and leaves out `README.md`, this report, its list and itself by their exact names, and the Markdown files under `docs/`.
- `verification/README.md`, the remediation report, the Phase 5 list and any other kind of file under `docs/` are now compared.
- The test names and assertions are as before. Cases were added for new files whose names resemble those left out.
- The baseline has a new name, `BASELINE`. `BASE` still names the audited commit `ea7bd16`, which `tests/test_secure_start.py` uses, so that test file is unchanged.
- Moving the baseline means that the files the remediation changed are now held as they are in `240b780`.
- The list and its hash were written by the implementing agent. Like before, the guard shows that a change is listed, not that anybody approved it.

## Proposed criteria

No approval of these four criteria is recorded. The owner's approval of the preview accepts what is open; it changes no status.

| # | Criterion | Status | Basis |
|---|---|---|---|
| 1 | Installation and verification reproduce on a clean machine | `PARTIAL` | the owner's computer with a new home and an empty tool cache, and throwaway containers: on CPython 3.14 with user namespaces allowed and iproute2 added, setup, fetch, `testing` and `enforcement` for a Python project passed and removal restored the project exactly. The JavaScript, .NET, Docker, Chromium, Trivy and Promptfoo checks were not run on a clean machine, and no second physical machine was used |
| 2 | Every "verified" cell in the integration matrix links to evidence | `PASS` | the matrix claims `VERIFIED` for none; every recorded-run link leads to an existing `INTEGRATED` record. Those records describe their own merges, not these files |
| 3 | License and attribution review is complete | `PARTIAL` | the files in the repository were compared with the pinned packages and the notices for the template parts added. The dependencies were reviewed by declared license only; not their license texts, the modules inside the Go binaries, the container images or the sources of the vulnerability database |
| 4 | No blocking finding is open, and the owner signs off | `BLOCKED` | the twelve findings of the Phase 5 audit are remediated but not closed, because the independent retest was blocked. The owner approved the experimental preview with this open, which closes no finding |

The roadmap's deliverable "final independent verification" is `NOT_RUN`.

## Checks

Run on 2027-01-01 on the computer where the work was done. Every step left the checked tree unchanged, and the Docker containers and volumes were the same afterwards. Logs are kept outside the repository, in `~/.cache/universal-ai-governance-verification/phase-6/`.

| Check | Result |
|---|---|
| `validate_inventory.py`, `agent_instructions.py check` | exit 0 |
| `upstreams.py verify`, then `vendored` | all 21 pins present and unaltered; no upstream file copied into the repository |
| `enforce.py run` | `PASS`, no finding; the earlier exceptions for secrets still apply |
| `supply_chain.py run` | `PASS`: no High or Critical finding, Medium findings listed, one exception; the same counts as on the Phase 5 merge |
| `ci.py run`, base `240b780`, the base's programs | `PASS` for the trial commit; `containers` and `browser` are `LOCAL_ONLY` and `NOT_RUN` there |
| `ci.py runtime` | `PASS`: the Docker and the Chromium claim |
| unit tests | `OK`; the count is in the log |
| `fault_inject.py`, all faults | every injected fault detected |
| `verify_phase4.py --only`, the seven clean-project checks | `PASS`. They write no evidence; the whole verifier applies to its own merge only |

The table shows the runs before the commit. After them only documents and the list of documented changes changed; no program did. During a later run a container that these checks do not use was started on the computer by something else; it was left alone.

Other checks of the same day, on the programs of `240b780`, which are the candidate's:

- A new project with an empty tool cache and a new home: detect, install, fetch, verify, a claim `ACCEPTED`, the same claim `REJECTED` after breaking the code, the commit hook refusing a commit, hook removal, uninstall and rollback. What was left is the project's own claims and records.
- Every sample project's claim or trace check: accepted.
- Installation and removal of Spec Kit, GSD Core, OpenSpec and Superpowers in throwaway homes; OpenSpec has no uninstall command and was removed by the steps in its README. The workflow tools leave some files or folders behind, which their integration READMEs describe. Also the CI runner checks and the Promptfoo self-test.

## After the merge

On 2027-01-01, for the merge `e73422c7bcad4138188f8eca7138f469f38d4a29`. This is the implementing agent's report, not an evidence record.

| Check | Result |
|---|---|
| GitHub, pull request 16, run 53150187639 | all checks, the gate and `uag/verdict` passed; `containers` and `browser` `LOCAL_ONLY`, `NOT_RUN` |
| GitHub, push to `main`, run 53150761699 | all checks and the gate passed |
| `ci.py runtime`, local | `PASS`: the Docker and the Chromium claim |
| `enforce.py run`, local | `PASS`, no finding; three earlier exceptions for secrets |
| `supply_chain.py run`, local | `PASS`: no High or Critical finding, 20 Medium, one exception |

## Found while verifying

1. **Python 3.11:** `uag.py fetch` stops with `unrecognized arguments`, and Semgrep and Hypothesis do not install. The guide and the README now require CPython 3.14 for the checks. The argument error alone has a one-line fix in `scripts/uag.py` (names before `--cache`), **not made**: it would not make the Python tools install on 3.11, and it changes a protected program, so CI would demand an owner's approving review.
2. **iproute2 was an undocumented requirement.** Without `ip`, `enforcement` is `BLOCKED` with a message that names only `unshare`, and `testing`, API and browser runs continue with the network open, recorded as `not isolated`. Documented; the programs are unchanged.
3. **The commit hook** was `BLOCKED` after following the guide, because pre-commit has to be fetched separately. Documented.
4. A hook that has run leaves `~/.cache/pre-commit` behind after removal. Documented.
5. The README showed a check of the Phase 4 evidence that reports stale on any later commit. Removed.
6. **A fault of this phase, caught by the checks:** the first release-candidate run failed in `ci.py run`, the unit tests and fault injection. The change of the guard had also moved `BASE`, which two tests of `test_secure_start.py` use for the audited commit. Corrected as described above, and every check was run again.
7. **Licensing:** GSD Core's default `config.json` template is in two sample files, and headings and sentences of the Spec Kit and GSD Core templates in others. The notices named the licenses and holders but did not hold the notice text that the MIT license asks for. Added to `THIRD_PARTY_NOTICES.md`.

## Not run, and open

- Independent verification of this phase: `NOT_RUN`.
- Audit findings H1 to H5, M1 to M6 and L1: not closed.
- P3B-AC17, branch protection: `NOT_RUN`, optional by the owner's decision. Nothing blocks a merge.
- Hosted Context7 lookup, which the auditor named as a condition of release: `NOT_RUN`, **deferred by the owner for this preview** (2027-01-01). The condition is not met.
- GitHub did not run the container and browser checks; they are local only.
- The generative steps of the three specification workflows were not repeated; their installation and removal were.
- macOS, Windows, ARM and other Linux architectures: unverified.
- No completion claim exists for this phase, because the repository has no `requirements.json` of its own. The statuses above are per command and per criterion.
- Private vulnerability reporting was not switched on at `e73422c`.

## Release steps

1. Done: the owner approved the experimental preview on 2027-01-01, with criteria 1 and 3 `PARTIAL` and 4 `BLOCKED`. None of it claims certification.
2. Done: pull request 16. The gate asked for no approval.
3. Done: the merge `e73422c`, and `ci.py runtime` `PASS` for exactly that commit.
4. Authorized, after the merge of the close-out that corrected this report: switch on private vulnerability reporting. The repository's Security tab shows whether it is on.
5. Not authorized: the tag `v0.1.0-preview.1` and the pre-release, as `docs/RELEASING.md` describes. The tagged commit needs its own `ci.py runtime` `PASS`. For the merge of the close-out that result is reported to the owner and not written here, because writing it would make a new commit.
