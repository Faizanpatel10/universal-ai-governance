# Project state

Last updated 2027-01-02. This file is a summary. Source code, Git history and evidence override it.

## Current phase

Phase 6, release preparation: **started by the owner on 2027-01-01 and merged into `main` the same day as `e73422c7bcad4138188f8eca7138f469f38d4a29` (pull request 16). At that commit nothing was tagged or published.** It prepares a first public preview, `0.1.0-preview.1`, not a certification. The owner has approved the experimental preview with the documented outstanding criteria and limitations, and has not yet authorized a tag or publication. Phase 6 is not complete: its criteria keep their statuses. What was done and checked, and what is open: `verification/phase-6-release.md`.

Phase 5, independent audit: **remediation merged into `main` on 2027-01-01 (pull request 13); final independent closure outstanding, so the phase stays open.** On 2026-12-31 an independent auditor examined the Phase 4 merge and reported twelve findings: five High (H1 to H5), six Medium (M1 to M6) and one Low (L1). The owner authorized their remediation the same day, on the branch `phase-5/audit-remediation`, created from that merge. Cause, change, tests, output and limits of each: `verification/phase-5-remediation.md`. The implementing agent's own retest found H3, H4 and M2 still open after the first round; the owner authorized the correction of these three the same day, and the second round made it. The agent calls no finding closed; the auditor retests.

**Final independent closure is outstanding.** On 2026-12-31 the owner reported that Codex blocked the independent security retest. No verdict of that retest is recorded, so none of the twelve findings is closed, and the remediation has had no independent review. The merge closes nothing. What was verified before and after it: `verification/phase-5-remediation.md`, "Merge and post-merge verification".

Phase 4, universal integration, is complete and merged. It lets other projects use the framework: `docs/GETTING_STARTED.md`.

**Phase 3 is closed with one open criterion.** GitHub gave the right verdict for both test pull requests (P3B-AC16 `PASS`). Branch protection (P3B-AC17) stays `NOT_RUN`: the owner decided on 2026-12-31 that it is an optional future configuration. Nothing blocks a merge. See `verification/phase-3-assessment.md`, written before that decision.

Phases 0 to 4, the remediation of Phase 5 and the preparation of Phase 6 are merged into `main` and on the official remote:

- The daily-readiness follow-up, S1-01 to S1-05, was committed as `b862dd9`, pushed and merged on 2027-01-02 as `dbe79b669dad0be921d6898e55fdfdb0b4309857` (pull request 18), with the same files as `b862dd9`. All nine checks passed at GitHub, for the pull request (run 53283462315) and for the merge (run 53284515399). **The gate failed in both, and so did `uag/verdict`**, only because no owner's review approves the six protected files (`E_NOT_APPROVED`): GitHub accepts no review by the author of a pull request. For exactly the merge, `ci.py runtime`, all nine checks and the gate passed locally, with the merge as its own trusted revision.
- The preparation of Phase 6 was committed as `fa1c867`, pushed and merged on 2027-01-01 as `e73422c7bcad4138188f8eca7138f469f38d4a29` (pull request 16). All checks, the gate and `uag/verdict` passed at GitHub (run 53150187639); the two runtime checks were `LOCAL_ONLY`, `NOT_RUN` there. The branch is kept.
- The record of the Phase 5 merge was committed as `92c139d`, pushed and merged on 2027-01-01 as `240b780d9b1f26f6af973208274b2269911c2b8a` (pull request 14). All checks, the gate and `uag/verdict` passed at GitHub (run 53125829532); the two runtime checks were `LOCAL_ONLY`, `NOT_RUN`. The branch is kept.
- The remediation of Phase 5 was committed as `09f84ea` and `bae4afe`, pushed and merged on 2027-01-01 as `8bda044b1989c0c70a2808ab6ffcbdf64f0183b8` (pull request 13). The branch `phase-5/audit-remediation` is kept.
- Phase 4 was committed as `ea0174a`, `242fef9` and `bbcad8d`, pushed and merged on 2026-12-31 as `ea7bd16b16825c952a6f06e279470c0da2286ed5` (pull request 12).
- Phase 3B was committed as `b445fd3`, `6022acb`, `440f899` and `d8027e1`, pushed and merged on 2026-12-30 as `8908bc1d48a0f5da03deed54bd9e73f22a95f630` (pull request 7), with the verdict `PARTIAL`. The correction of the verdict was committed as `18a5c0c` and `4f13e5b` and merged by the owner the same day as `e3f7a375023e04d3c0373a4c7719fbb1111cb950` (pull request 10). The record of P3B-AC16 was committed as `f7cd2f5` and `7c572e4` and merged on 2026-12-31 as `e10cfd972d0d2b6c376a439683939cf5e9ca0127` (pull request 11).
- Phase 3A was committed as `b0c6763`, pushed and merged on 2026-12-30 as `d9a117ccab9d37001f4c551efdd494b1108ac1b2` (pull request 6).
- Phase 2B was committed as `dfca28d`, pushed and merged on 2026-12-29 as `78e80f6352c566f90694e48ae667b78727198351` (pull request 5).
- Phase 2A was committed as `6daa44e`, pushed and merged on 2026-12-28 as `1f4c11416b773b83fbad04f1f7dd12e7751c5519` (pull request 4).
- Phase 1B was merged on 2026-12-28 as `b245f1b73cc9240a49bcc8406fef6225ae592176` (pull request 3). Phase 1 is closed out by the owner's decision of that day, with the machine verdict `PARTIAL` (P1B-AC28 is manual) and one accepted exception to roadmap criterion 12; it is not a full PASS.

Phase 5 stays open beside Phase 6: its independent closure is outstanding.

## Approved decisions

- Exactly 21 upstream repositories in groups of 6, 7 and 8.
- Original framework code is MIT licensed. The existing LICENSE stays unchanged.
- The repository is public.
- Upstream tools are referenced, not copied.
- No commit, push, merge, release, deployment or global installation without owner approval.
- The 15 Phase 1 criteria in `docs/ROADMAP.md` were approved on 2026-12-26. Phase 1A was authorized that day and Phase 1B on 2026-12-27.
- 2026-12-28: P1B-AC28 passed the owner's manual check of 2026-12-27 (Claude Code v2.1.358, automatic memory disabled), recorded in `verification/phase-1-assessment.md`.
- 2026-12-28: GSD Core 1.26.0's npm update check is accepted as a documented exception to roadmap criterion 12. Its hook is not removed. Reassess when upgrading GSD Core.
- 2026-12-28: one local commit of Phase 1B approved; it was then pushed and merged through pull request 3.
- 2026-12-28: the five Phase 2 criteria in `docs/ROADMAP.md` approved, and Phase 2A authorized for TEST-07 to TEST-10 only.
- 2026-12-28: one local commit of Phase 2A approved, subject to six checks (mutant reviews, timeouts, skips, advisories, earlier evidence, statuses). It was then pushed and merged through pull request 4.
- 2026-12-28: two StrykerJS timeouts accepted as exceptions for the sample `examples/test-integrity/javascript` only: the mutants that empty the body of the loop in `src/parcels.ts` and that turn `left -= maxGrams` into `left += maxGrams`. Neither ever returns, so no assertion can catch it. They stay reported as timeouts, are never counted as killed, and the sample's detection rate stays 84.6 percent. No other mutant, project or timeout is covered. The Phase 2A evidence already shows them this way and is unchanged.
- 2026-12-28: Phase 2B authorized for TEST-11 to TEST-13 only, with an existing local Docker daemon, no change of Docker's global configuration, no privileged container and no sensitive host mount.
- 2026-12-29: one commit of Phase 2B, its push and its merge through pull request 5.
- 2026-12-29: Phase 3A authorized for ENF-14, ENF-17, ENF-18 and ENF-19 only, run locally, in disposable repositories, without uploading code and without activating branch protection. The four stay `INTEGRATED`. The directive allows an exception for the public Context7 file hash if it is restricted to that hash and its context; the owner approved the entry in `uag-profile.json` and the 18 criteria that day.
- 2026-12-29: one local commit of Phase 3A approved, on condition that no unresolved high-risk finding affects an implemented path. The advisory review found one (GO-2026-7038 in Conftest), so nothing was committed then.
- 2026-12-29: the owner authorized a remediation instead of accepting that risk: bounded checks of every document before Conftest, limits on its time, memory and output, and `BLOCKED` where the tools cannot be isolated from the network. One local commit is approved if all 18 criteria pass with current evidence. The 18 criteria are unchanged.
- 2026-12-30: one commit of Phase 3A, its push and its merge through pull request 6.
- 2026-12-30: Phase 3B authorized for ENF-15, ENF-16, ENF-20 and ENF-21 only. Not allowed: committing, pushing, merging, activating branch protection or rulesets, registering a runner or installing a service, paid API calls, and starting vulnerable containers. Advisories may not be suppressed silently.
- 2026-12-30, later: the owner authorized one local commit of Phase 3B (`b445fd3`), then the correction of the gate job and, if the complete run has only P3B-AC16 and P3B-AC17 open, a second local commit (`6022acb`). Then two more: a correction of this file, and the evidence of a complete run on that correction. Still not allowed: pushing, merging, amending a commit, branch protection and Phase 4.
- 2026-12-30, after that: the owner authorized the push and pull request 7, merged it, and authorized two disposable pull requests for P3B-AC16 and the correction of the verdict in a pull request of its own. The agent does not merge, set statuses, activate branch protection or start Phase 4.
- 2026-12-31: the owner authorized recording P3B-AC16, pull request 11 and its merge by the agent with a merge commit.
- 2026-12-31, last: the owner approved one commit of Phase 4, its push and pull request 12, then a correction, one complete verification of it, a separate commit of the evidence and their push. Not approved: the merge and Phase 5.
- 2026-12-31, later: the approach is simplified. No GitHub App, second account or other infrastructure. P3B-AC17 stays `NOT_RUN`, and branch protection is an optional future configuration. Phase 4 starts according to the roadmap, within this repository, without unnecessary features or dependencies and without repeating earlier phases. Evidence, criteria and security controls stay. Results are reported before any commit, push or merge.
- 2026-12-31, after that: pull request 12 was merged with a merge commit. An independent audit was made of the merge.
- 2026-12-31, Phase 5: the owner authorized the remediation of all twelve findings in one phase, including factual corrections of `governance/RULES.md` that weaken no binding rule. P3B-AC17 stays deferred. Not allowed: committing, pushing, merging, Phase 6, new infrastructure and unrelated features.
- 2026-12-31, Phase 5, later: after the agent's retest the owner authorized the correction of H3, H4 and M2, an explicit list of the allowed changes to earlier files, and the correction of unsupported statements about approval. The same things stay not allowed.
- 2026-12-31, Phase 5, after that: the owner approved a narrow change of `governance/ci-policy.json`. The samples `examples/integration-validation/service` and `web` are classified as needing local runtime verification: they stay in CI for settings, traceability and evidence, are reported there as `LOCAL_ONLY` or `NOT_RUN` and never as `PASS`, need a successful local run before a release, and a change that affects them ends their evidence. An unexpected pass in pytest is rejected. No other requirement is weakened. Committing, pushing and merging stay not allowed.
- 2026-12-31, Phase 5, last: a further retest by the agent found H4 still open. The owner authorized an isolated start of Python for the command line, the launchers, the checks' own processes and CI, for H4 only. The same things stay not allowed.
- 2026-12-31, Phase 5, fourth directive for H4: the agent's closure review found that `PYTHONEXECUTABLE` and `__PYVENV_LAUNCHER__` still decided which Python ran the tools. The owner authorized the correction: interpreter identity from a trusted source, clean variables, links, the check of an installed hook, and upgrades from the framework's own checkout. Then the implementation stops and the auditor verifies. No commit, push or merge.
- 2026-12-31, Phase 5, then: the owner reported that Codex blocked the independent security retest, and authorized one commit of the completed remediation, its exact-commit verification, the push of the branch and a pull request. The missing independent closure is to be documented, and evidence and limitations stay. Merging stays not allowed.
- 2027-01-01, Phase 5: the owner authorized the correction of how the workflows start the programs, on the same branch and pull request: compatible with `main` and with the remediation, no weaker isolation, no unwanted bytecode files, then commit and push. The independent-review limitation stays documented. Merging and Phase 6 stay not allowed.
- 2027-01-01, Phase 5, later: the owner, reporting their review of the protected changes, had the agent merge pull request 13 with a merge commit, keep the branch, and verify the merged commit at GitHub and with the local runtime checks. No CI verdict was to be overridden and nothing presented as independent certification. P3B-AC17 stays deferred and independent closure outstanding.
- 2027-01-01, Phase 5, then: the owner authorized the record of the merge: the branch `phase-5/closeout-docs`, changes of this file and of the remediation report, a commit, a push, a pull request and the check of the new verdict workflow. Not a merge, no change of an implementation file and not Phase 6.
- 2027-01-01, Phase 6: the owner started it according to the roadmap, on `phase-6/release-preparation` from `240b780`: documentation for a first public preview, all 21 integrations kept in this repository, how to add one, licensing and release documents, outdated state statements, the change guard tied to the authorized baseline without weakening it, checks from a clean project and the release-candidate checks with the local runtime ones, and all limitations. No new tools, infrastructure, features or unnecessary audits. No commit, push, merge, tag or publication until the owner has reviewed the final report. No separate approval of the four proposed Phase 6 criteria in `docs/ROADMAP.md` is recorded.
- 2027-01-01, Phase 6, then: the owner approved committing on the branch. With it: the criterion statuses stay as they are; Python 3.14, network isolation and supported platforms are documented; the licensing of the included files and templates is confirmed; independent verification and P3B-AC17 stay outstanding; the hosted Context7 verification is deferred for this preview. No push, merge, tag or publication.
- 2027-01-01, Phase 6, after that: the owner approved the push, pull request 16 and its merge with a merge commit.
- 2027-01-01, Phase 6, close-out: the owner approved the experimental preview with the documented outstanding criteria and limitations. Authorized: the branch `phase-6/release-closeout`, the correction of this file and of `verification/phase-6-release.md`, a push, a pull request, its merge if all GitHub checks and `uag/verdict` pass, the runtime verification of that merge and switching on private vulnerability reporting. Not authorized: a tag or publication. No further documentation cycle.
- 2027-01-01, daily readiness: the owner authorized S1-01 to S1-05 on `daily-readiness/s1-01-05`, from `10f08de`.
- 2027-01-02, daily readiness: the owner authorized the corrections listed in the section on it below, new container and browser records, and a complete verification. Not allowed: committing, pushing, merging, S1-06, weakening a control or passing the approval gate by.
- 2027-01-02, daily readiness, then: the owner asked for the missing fault injection of S1-01, S1-03 and S1-04, and for a new complete verification. Not allowed: committing, pushing, merging, S1-06 or unrelated changes.
- 2027-01-02, daily readiness, last: the owner approved the six protected files, one commit, its push and pull request 18, which was then merged.
- 2027-01-02, integration extensibility (S1-06): the owner authorized a documented, extensible registry, so that integrations can be added without rewriting the framework, on `feature/integration-extensibility`, with regression tests and acceptance criteria. All 21 integrations, their pins, the security controls and the historical evidence are kept. Not allowed: automatic execution of arbitrary plug-ins, unnecessary dependencies, additional services, committing and pushing. Commit messages, branch names and pull request titles are descriptive English without internal task identifiers.
- From the Phase 2A directive: tools are chosen per language (.NET, Python, JavaScript and TypeScript); no project needs all of them. A timeout, an equivalent mutant or an inconclusive result is never reported as a detection.
- From the Phase 1B directive: Spec Kit, GSD Core and OpenSpec are alternatives; a project profile selects at most one, and it owns specification and planning. Superpowers may add testing, debugging and review practices; UAG keeps its own evidence-based verification.

## Completed requirements

- Phase 0: P0.1 to P0.7.
- Phase 1A: the 19 criteria in `verification/acceptance/phase-1a.json`; P1A-AC19 was done by the owner (`verification/phase-1a-closure.md`).
- Phase 1B: the 28 criteria in `verification/acceptance/phase-1b.json`, derived by the implementing agent. The evidence record states the result of each automated one. P1B-AC28 is the owner's manual session check: the owner reported PASS (see above), and the record keeps `NOT_RUN` by design.
- Phase 2A: the 17 criteria in `verification/acceptance/phase-2a.json`, derived by the implementing agent. The evidence record states the result of each.
- Phase 2B: the 17 criteria in `verification/acceptance/phase-2b.json`, derived by the implementing agent. The evidence record states the result of each.
- Phase 3A: the 18 criteria in `verification/acceptance/phase-3a.json`, derived by the implementing agent. The evidence record states the result of each. Roadmap criteria 1 and 5 of Phase 3 are covered for these four tools.
- Phase 3B, **in part**: the 22 criteria in `verification/acceptance/phase-3b.json`, derived by the implementing agent. The evidence record states the result of each. P3B-AC16 and P3B-AC17 need GitHub and the owner.
- Phase 4: the 14 criteria in `verification/acceptance/phase-4.json`, derived by the implementing agent. The evidence record states the result of each.
- The agent's assessment of Phase 3 against the five roadmap criteria: `verification/phase-3-assessment.md`.
- The agent's assessment of Phase 2 against the five roadmap criteria: `verification/phase-2-assessment.md`.
- The agent's assessment of Phase 1 against the 15 roadmap criteria: `verification/phase-1-assessment.md`.

## Verified implementations

See the evidence records. What exists:

- **Superpowers (GOV-01):** pinned at 7.1.0; `scripts/check_completion.py` is the machine-checked part. Uninstall leftovers are now compared before and after, against the list in its README.
- **AGENTS.md (GOV-05):** `scripts/agent_instructions.py` generates the files of six agents from one source; the source now includes the specification workflow rules.
- **Context7 (GOV-03):** pinned at 4.9.20, optional and off by default.
- **GitHub Spec Kit (GOV-02):** `specify-cli` 1.5.1 from hash-locked wheels in the cache. `examples/spec-kit-demo/` was built from constitution to converge.
- **GSD Core (GOV-04):** `@opengsd/gsd-core` 1.26.0 from a lock file, installed locally only in throwaway copies. `examples/gsd-core-demo/` has two phases, with a pause in the middle of phase 2 and a resume from the saved files; the paused state is kept in `recovery/paused/`.
- **OpenSpec (GOV-06):** `@fission-ai/openspec` 2.5.0 from a lock file, upgraded from 2.4.2 on 2026-12-30. `examples/openspec-demo/` holds a real change to an existing module, with the original kept in `baseline/`.
- **Shared:** `scripts/workflow_profile.py` (one workflow per project, and who owns each step), `scripts/spec_trace.py` (every requirement to a done task, a test that names it and an accepted claim), `scripts/upstreams.py` (now also pip runtimes), `scripts/verify_phase1b.py` (the Phase 1B criteria).

- **Test integrity (TEST-07 to TEST-10):** `scripts/test_integrity.py` checks a project's language profile and runs its tests, a mutation tool or Hypothesis on a copy without network; `scripts/test_results.py` judges the tools' own output; `scripts/check_completion.py` now keeps and judges those results for completion claims. Samples with deliberately broken code and weak tests: `examples/test-integrity/`. Pins: `02-testing-and-validation/integrations/upstreams.lock.json`. `scripts/verify_phase2a.py` runs the Phase 2A criteria.
- **Running applications (TEST-11 to TEST-13):** `scripts/live_validation.py` runs Playwright with a real browser, Testcontainers with a real PostgreSQL server, or Schemathesis against a local API; `scripts/live_results.py` judges the reports; `scripts/check_completion.py` accepts them as evidence. A project declares its capabilities in `uag-profile.json`. Samples and deliberate defects: `examples/integration-validation/`. Pins: `02-testing-and-validation/integrations/upstreams-2b.lock.json`. `scripts/verify_phase2b.py` runs the Phase 2B criteria.

- **Local enforcement (ENF-14, ENF-17 to ENF-19):** `scripts/enforce.py` runs Semgrep with this repository's own rules, Gitleaks on files and history, and Conftest with the policies in `03-independent-enforcement/policies/`; `scripts/safe_documents.py` checks the documents before Conftest reads them; `scripts/enforcement_results.py` judges the report; `scripts/check_completion.py` accepts no claim without it in a project whose profile has an `enforcement` section; `scripts/local_hook.py` manages an opt-in pre-commit hook. Sample and deliberate violations: `examples/local-enforcement/`. Pins: `03-independent-enforcement/integrations/upstreams.lock.json`. `scripts/verify_phase3a.py` runs the Phase 3A criteria. This repository's own `uag-profile.json` uses it; the hook is not installed here.

- **Supply chain (ENF-20):** `scripts/supply_chain.py` runs Trivy on lock files, configuration files and images; `scripts/supply_chain_results.py` judges; `scripts/trivy_database.py` fetches and checks the database. A `supply_chain` section in the profile makes it a condition of every completion claim.
- **Statements (ENF-21):** `scripts/ai_evaluation.py` lets Promptfoo compare an agent's statement with the records. Fixtures and assertions: `03-independent-enforcement/evaluation/`. No model is called.
- **CI (ENF-15):** `.github/workflows/`, `governance/ci-policy.json`, `scripts/ci.py`, `scripts/ci_results.py` and the workflow rules in `03-independent-enforcement/workflow-policies/`. `scripts/runner_check.py` runs the pinned runner without GitHub.
- **Local rehearsal (ENF-16):** `scripts/local_ci.py` runs a trusted workflow with act.
- **Phase 3B, shared:** pins in `03-independent-enforcement/integrations/upstreams-3b.lock.json`; `scripts/verify_phase3b.py` runs the criteria; the proposal for GitHub is in `03-independent-enforcement/ci/`. Semgrep and Gitleaks now have memory limits.

- **Other projects (Phase 4):** `scripts/uag.py` sets up, checks, upgrades, rolls back and removes the framework in another project; `scripts/installer.py` does the work; `scripts/project_launcher.py` is copied there as `governance/uag.py`. `scripts/agent_instructions.py` can now write the files of chosen agents only. `scripts/fault_inject.py --since COMMIT` injects only the faults whose files or tests changed. `scripts/verify_phase4.py` runs the criteria. No upstream and no dependency was added.

In the registry these twenty-one are `INTEGRATED` with verification `NOT_RUN`. None is `VERIFIED`: that is a separate owner decision.

## Findings recorded in Phase 6

- The commit hook of another project was `BLOCKED` after following the guide: `governance/uag.py fetch` does not download pre-commit, and the guide did not say so. The guide says so now. No program was changed.
- A hook that has run leaves `~/.cache/pre-commit` behind after removal. The guide lists it now.
- On Python 3.11, seen in a clean container on 2027-01-01, `uag.py fetch` stops with `unrecognized arguments` and the Python-based tools do not install. The documents now require CPython 3.14 for the checks. The argument error has a one-line fix in `scripts/uag.py` that was not made; it is the owner's decision.
- iproute2's `ip` is needed besides `unshare` and was not documented. Without it `enforcement` is `BLOCKED` and test, API and browser runs continue with the network open, recorded as `not isolated`. Documented; no program changed.
- Private vulnerability reporting was not switched on at `e73422c` (read from GitHub on 2027-01-01). The owner then authorized switching it on after the merge of the close-out; GitHub shows the current setting. `SECURITY.md` is written for both states.
- The new verdict was seen to refuse once at GitHub: pull request 15, a disposable test that changed a protected file, closed unmerged (2027-01-01, run 53126679418, verdict run 53126967899). `tests` failed on the change guard, and `uag/verdict` was `failure`, both for the failed tests (`E_CHECK_FAILED`) and for the unapproved workflow change (`E_PROTECTED_CHANGE`, `E_WORKFLOW_CHANGED`). With two reasons to refuse, it does not show either alone.
- Licensing: the samples hold GSD Core's default `config.json` template and headings of Spec Kit and GSD Core templates, and the notice text that their MIT license asks for was missing. Added to `THIRD_PARTY_NOTICES.md`.

## Findings recorded in Phase 5

- **The audit's findings were real.** Each was reproduced on the audited commit before anything was changed. Details: `verification/phase-5-remediation.md`.
- **Python loads files from the project.** A module beside `governance/uag.py`, a `unittest.py` at the top of a candidate, a `pre_commit.py` and any folder in `PYTHONPATH` could answer in the framework's place. The programs now start with `-I -S`: `scripts/secure_start.py`. The phase verifiers were not edited; `secure_start.py NAME` starts them in the same way.
- **The Phase 4 verifier cannot pass on the remediated files.** It requires the Phase 4 branch and unchanged controls of earlier phases, and the audit asked for changes to several of them. Verifiers, criteria, recorded evidence and the registry were not touched. The Phase 4 evidence is checked in a clean clone of its merge.
- **Existing tests were adapted,** because they asserted what the audit calls a defect or used a stand-in that is no report of the framework. Every one is listed in `verification/phase-5-remediation.md`. No review of them is recorded: the owner's review before the merge was of the protected changes, and `tests/` is not protected.
- **The first run of pull request 13 at GitHub checked nothing.** The changed workflow started the programs of `main` in a way they could not run in. Corrected on 2027-01-01, together with the bytecode caches that `python3 -I -S` wrote: `verification/phase-5-remediation.md`, "Found while committing, and corrected". The results of GitHub's runs are in the pull request.
- **After the merge, the run on `main` was red in `gate` only** (53123635713): protected files without an approval, which a push cannot have. It was left as it is. Started by hand, the same workflow let the merged commit judge itself (53123967859) and passed. That approves nothing and is not independent.
- TEST-12, ENF-16 and ENF-20 were blocked for the auditor, who had no Docker images. They ran on the owner's computer; the results are in the same document.

## Findings recorded in Phase 4

- **The first run of pull request 12 failed in `tests`, although all tests passed.** Git 2.56.1 at GitHub prints a hint when it clones a detached commit. A new test let it into the log, where it split the result lines of three tests, so CI could not account for them and refused the run. The test now captures Git's output; the check was not changed. Git 2.53.0, used locally, prints nothing there.
- **Merging an agent file changed Windows line endings.** `agent_instructions.py install --merge` promised to keep the existing text byte for byte, but turned CRLF into LF. Fixed, with a test.
- A supply-chain check on a project without lock files fails, because it assessed nothing. `detect` therefore suggests only checks that have something to check, and `install` refuses the others.
- The launcher is itself Python, so in every project that chooses `enforcement` static analysis has a file to scan and is mandatory.
- Trivy's database is too old after 72 hours, and fetching missing tools did not renew it. `uag.py fetch` does.
- The scripts that projects use can be read by Python 3.11. The tests of the installer and the agent files also passed there, in a container without network, run by hand on 2026-12-31 and not part of the evidence. The verifiers of Phases 1B to 3B need 3.12 or later.
- `governance/RULES.md` said that the workflows had not run on GitHub. Corrected in Phase 5 with the owner's authorization; no rule was changed.

## Findings recorded in Phase 3B

- **`dependencies` has no open High or Critical finding,** by Trivy's database of 2026-12-30. It had 60. The owner authorized the remediation in two directives of 2026-12-30:
  - OpenSpec 2.5.0 removed all 21 findings in `tar`. Earlier documents said 20; that was a counting error.
  - The StrykerJS sample has a lock file with the same 214 packages as the tool's runtime.
  - The PostgreSQL sample and act's jobs use Chainguard's images, by digest. The sample now runs on PostgreSQL 19, and its test of the server's version expects that. Origin, licenses, terms of use and what is not guaranteed: `03-independent-enforcement/integrations/IMAGES.md`.
  - Semgrep's `mcp` is **not fixed**. The owner approved an exception for this one advisory and version until 2027-03-30. It counts only in a run that confirms that nothing but `semgrep scan` can be started and that tools have no network: `03-independent-enforcement/integrations/EXCEPTIONS.md`.
  - Successor records of both samples lie beside the unchanged old ones.
  - Repeated checks: `verification/evidence/remediation-2026-12-30/record.json`, written by `scripts/verify_remediation.py`.
- The 24 advisories left open in Phase 3A were reviewed with a call graph. None is reachable by the commands UAG runs; none is fixed upstream. The Conftest pin stays, because no release contains the fix of GO-2026-7038.
- An agent that uses the owner's `gh` login has the owner's rights. It could switch off any branch protection. This has to change before protection means anything.
- The owner is the only collaborator, and GitHub lets nobody approve their own pull request. The proposed rules therefore need a second identity.
- A candidate that prints the summary of a passing test run was one of the attacks tried. The gate compares the tests that ran with those in the source.
- act leaves a volume behind, reads a project's `.actrc` and mounts the Docker socket by default. The adapter handles all three.
- Promptfoo opens `file://` values and renders templates in its variables. Untrusted answers therefore reach it only as the provider's reply.
- Trivy leaves development packages out of a lock file without saying so. The adapter called such a file assessed. It now includes them, and every run plants one that must be found.
- **P3B-AC02 and P3B-AC19 were amended** with the owner's approval of 2026-12-30. They accept exactly the changes listed in `verification/acceptance/phase-3b-authorized-changes.json`, each file and registry entry with its hash before and after. Any other change of an earlier file, and any further change of a listed one, still fails.
- The first two complete runs of `verify_phase3b.py` gave `FAIL`. Four causes were defects, now fixed. `ci.py` let `git status` write the candidate's index while another check copied it, which could block a run; it is read-only now. The test of the sandbox did not look into `/home`, so a sandbox that shows it would have passed; the sandbox itself did hide it. A history that Git cannot read was judged `BLOCKED` or `FAIL`, depending on how far Gitleaks had got; it is always `BLOCKED` now, and was never a pass. A test server wrote its request log into the lines of `unittest`, so CI could not read one result and refused the run.
- The other causes were the machine: `/tmp` was full, tests with a time limit competed with other work, another project started and removed a container during the comparisons, and the network failed for a moment. The verifier now runs the Phase 2B checks alone. Set `TMPDIR` to a directory on a disk, and start no containers during the run.
- **The complete run after the remediation, on 2026-12-30, gave `FAIL` in P3B-AC03,** for two reasons. The owner authorized both fixes the same day.
  - `IMAGES.md` linked to a GitHub repository outside the approved upstreams, which Phase 0 forbids. It now names that repository without a link; the signature check in it still requires the exact identity.
  - A `.git`, `.hg` or `.svn` in a directory above the temporary directory made Semgrep use that directory's ignore rules and leave out `tests/` or every file. The run was `BLOCKED`, not passed, because `enforce.py` compares the files scanned with those expected. The scan now has a project root of its own. On this computer the cause was an empty `/tmp/.git`, of unknown origin; it was not touched.
  - The targeted checks before that run had left out the Phase 0 rule. Run P3B-AC03 alone before a complete run.
- **The gate job could not work.** `uag-checks.yml` called `gh api` with `--slurp` and `--jq`, which `gh` refuses together, so the job would have failed for every pull request. It was found by reading the workflow before the first commit of this phase, `b445fd3`, which still contains it. The local checks never ran that step. The owner authorized the correction on 2026-12-30:
  - `gh` now hands all pages to `jq`, in a shell where a failure of either ends the job. The step that reads the policy has that shell too.
  - The gate refuses a malformed list of reviews, and a candidate that is not the commit the workflow asked about.
  - The tests run the steps as they stand in the workflow. The agent also ran the corrected step once against GitHub, on public pull requests with several pages of reviews; that is a statement of the agent, not stored evidence.
- **Evidence belongs to a commit of this branch.** P3B-AC01 accepts the Phase 3A merge or a `HEAD` that holds exactly the verified files. `--check` compares the files, and it also requires that the recorded commit is `HEAD` or one of its ancestors. The complete run for `6022acb` was made on a trial commit in a disposable clone, so `--check` refused the evidence in that commit although the files were the same. The message of `6022acb` and an earlier version of this file wrongly said that only the files are compared. The order that works: commit the files, run `python3 scripts/verify_phase3b.py --cache DIR --state committed` in a clean clone of exactly that commit, then commit the evidence alone. The owner authorized that on 2026-12-30.
- **First runs at GitHub, 2026-12-30 (P3B-AC16).** Two disposable pull requests, not to be merged, were judged against `8908bc1` on GitHub's machines:

  | | Pull request 8, compliant | Pull request 9, noncompliant |
  |---|---|---|
  | Change | one documentation file | one test that fails on purpose |
  | Commit | `8af99a987123556d763c6d471f1607362bf4a4bd` | `823c670c8e380f2af18ba09cca53e22ac53b80fe` |
  | Run of `governance` | 52838093001, success | 52838106920, failure |
  | Checks | all nine passed | `tests` failed, the others passed |
  | `checks / gate` | success | failure |
  | Run of `governance-verdict` | 52838329627 | 52838364270 |
  | `uag/verdict` | failure, **wrong** | failure, right |

  Earlier runs, both failed as expected because the revision compared with had no `scripts/ci.py`: 52836740983 for pull request 7 and 52837489248 for the merge on `main`.
- **The verdict was wrong for every pull request.** It compares the files in `.github` with GitHub's list, which contains folders, while `git ls-tree -r` lists none. So it always saw a changed workflow, and demanded the owner's approval. It failed closed. The stand-in in the unit tests had no folders, so no test noticed. The comparison now leaves folders out, still sees files, modes, links and submodules, and refuses a list that is malformed, cut off or incomplete. A test uses GitHub's recorded answer. The agent replayed the corrected code on both runs without writing to GitHub: success for 8, failure for 9. The next entry has the runs after the merge.
- **Runs at GitHub with the corrected verdict, 2026-12-30 (P3B-AC16).** Both pull requests were brought up to date with `main` and judged against `e3f7a375023e04d3c0373a4c7719fbb1111cb950`, with the code from there, on GitHub's machines. `github-actions[bot]` set every status:

  | | Pull request 8, compliant | Pull request 9, noncompliant |
  |---|---|---|
  | Commit | `89dcbfe30173c9077c2d2a776f7f387ebb5f1efa` | `fe2fc53042b63acd9dae85be7f1a22571c5b8760` |
  | Run of `governance` | 52847913134, success | 52847920019, attempts 1 and 2, failure |
  | Run of `governance-verdict` | 52848180131 | 52848183097, then 52848878335 |
  | Checks | all nine passed | attempt 2: only `tests` failed, with `test_ac16_deliberate_failure` as the only failed test |
  | `uag/verdict` | **success** | **failure**, both times |

  In attempt 1 of pull request 9 `enforcement` had no result either: the download of the pinned Gitleaks archive from GitHub failed with an HTTP error. The verdict refused the missing result. The agent had GitHub repeat the failed jobs on the same commit, to see the planted test as the only reason. `check_hosted_execution` in `scripts/verify_phase3b.py`, unchanged, returned `PASS` on 2026-12-31. `verification/evidence/phase-3b/record.json` has the result of the last complete run.
- **`enforcement` failed once at GitHub without a finding.** The run on `main` after the merge of pull request 10, 52847638718, was red. The protected files without an approval were expected. `enforcement` was also `BLOCKED`, because Semgrep's engine ended early. It failed closed. The agent investigated on 2026-12-31 and found no reproducible defect:
  - Run 52844241829 passed with the same files, trusted revision and configuration. Of the six completed `enforcement` checks compared, this one failed. It took 24 seconds, the others 5 to 6.
  - UAG's own limit is an unlikely cause. Semgrep reserved 3.0 GB of the allowed 6 GB and used 0.17 GB. With a limit of 2 GB it failed with the same message, but sooner than a normal scan, not later.
  - 19 unchanged local scans passed, 18 of them on four processors. Killing the scanning engine from outside gave the same message.
  - So a passing disturbance of GitHub's machine is the likely cause. It is not proven: Semgrep prints this message for every early end, and its exit code was not kept.
  - No limit, rule or check was changed. The failed job was not repeated, because that would replace its stored result.
- The license check of Phase 3A takes any line that starts with `pattern:` for a Semgrep rule. The workflow therefore writes that option of `download-artifact` on one line with the others; the check is unchanged.
- Two optional npm packages in the Promptfoo lock are held at older versions, because the current ones trip the secret scan of Phase 0. They are never installed.

## Findings recorded in Phase 3A

- Three of the tools can look clean without having looked: Gitleaks exits 0 on a directory that is no repository, Conftest ignores failing built-in functions, Semgrep leaves out `tests/` and files it cannot parse. Every run therefore plants violations that must be found, and compares what was scanned with what should have been.
- Gitleaks leaves out merge commits by default; the adapter adds them.
- The known Gitleaks finding is the public SHA-256 of a file in the Context7 package. The verifier recomputes it. The exception covers that rule, file and exact match only, and it is counted in every report.
- pre-commit writes its configuration path relative to the repository. A stand-in in the unit tests did not, so the first real run failed to recognise its own hook. Both are fixed.
- `pre-commit install` also writes to `~/.cache/pre-commit`. The agent's first test runs created that directory on the owner's computer; it held only paths of throwaway repositories and was removed. `local_hook.py` now gives pre-commit a temporary store.
- A blocked scan was first judged `FAIL`, because the policies repeated it as a violation. It is now `BLOCKED`.
- Fault injection showed one new test that passed for the wrong reason (exceptions used for another finding). It is fixed.
- Known advisories apply to dependencies of Semgrep, Conftest and Gitleaks. A crafted JSON file in a checked project could stall Conftest (GO-2026-7038, High, not fixed upstream). `scripts/safe_documents.py` now refuses such files before Conftest starts; the pinned Conftest itself stays vulnerable. 24 other advisories for the two Go binaries, 12 of them High, were left unassessed until Phase 3B. Review: `03-independent-enforcement/integrations/ADVISORIES.md`.
- Where no network namespace could be made, the enforcement tools ran with network access and could still pass. That fallback is removed: the run is `BLOCKED`, and a report that does not say it was isolated supports no claim.
- A unit test of the new checks found that a directory in place of a document crashed the reader. It is refused now.

## Findings recorded in Phase 2B

- Playwright exits 0 when a test is skipped, and a browser that does not start looks like failing tests. The adapter fails the first and reports the second as `BLOCKED`.
- Playwright's browser download checks no hash. `upstreams.py` fetches the browser itself and checks a pinned SHA-512.
- Testcontainers by default starts a container that mounts the Docker socket, and publishes ports on every network interface. The adapter disables the first and cleans up itself; the sample binds to 127.0.0.1.
- A flaky browser test or a partly failed browser was first judged `FAIL` because too few tests had passed. A unit test showed it; both now have their own verdict.
- No known advisory applied to the locked npm, NuGet and PyPI packages on 2026-12-28 (npm audit, NuGet audit, OSV). The browser and the PostgreSQL image were not scanned.

## Findings recorded in Phase 2A

- Stryker.NET, StrykerJS and Mutmut all exit 0 when mutants survive. The adapter exits 1.
- Stryker counts a timeout as detected, and Mutmut counts an internal error of pytest as killed. Neither counts as a detection here.
- Mutmut leaves out code marked `# pragma: no mutate` without a trace. The adapter fails the run.
- The samples need one review of an equivalent mutant (C#) and two of timeouts (TypeScript), with reasons in their `uag-profile.json`. The StrykerJS result is a pass because of those two reviews; they are never counted as killed. The checks before the commit found that the first C# justification held for the value but not for the printed text, and that a third timeout was a mutant the tests do catch. Both are fixed.
- Stryker.NET leaves about 33 MB in the temporary directory at each run. The adapter gives it a private one.
- On a busy machine Stryker.NET reported false timeouts and once crashed, both because of short default waits. The runs were INCONCLUSIVE and FAIL, not PASS. Longer waits are now set; details in `02-testing-and-validation/integrations/stryker-net/README.md`.
- `npm audit` reports seven moderate advisories below StrykerJS and Mocha. Two are reachable with a project's own file patterns and could hang its run. Details: `02-testing-and-validation/integrations/stryker-js/README.md`.

## Findings recorded in Phase 1B

- OpenSpec sends telemetry by default (command name, version, an anonymous id, to `edge.openspec.dev`); UAG runs it with `OPENSPEC_TELEMETRY=0`, which nothing enforces when it is run directly. Its `init` installs skills globally unless `--scope project` is given, always writes `~/.local/share/openspec/projects.json`, and its documented removal leaves files.
- OpenSpec's `archive --yes` archives a change with open tasks after a warning; only the non-interactive `archive --json` refuses.
- GSD Core's `--uninstall` leaves a settings file and two empty directories, although its architecture document says it removes all settings. Its required dependency `@anthropic-ai/claude-agent-sdk` is not open source ("All rights reserved", Anthropic's legal agreements); only its optional MCP server loads it. Its `SessionStart` hook runs an update check (`npm view`, a GET to `registry.npmjs.org`) that no option in 1.26.0 turns off.
- Spec Kit contacts `api.github.com` only for `specify self check`, which UAG never runs. Its integration uninstall keeps `.specify/`.
- Superpowers' uninstall leaves the leftovers its README lists, now machine-checked.

## Review so far

Phase 6 has had no independent review. Two AI reviews covered Phase 0. On 2026-12-31 an independent auditor, another AI, examined the Phase 4 merge with all phases in it; its findings are above. The remediation of those findings has had no independent review: Codex's retest of it was blocked. Before that, Phases 1A to 4 had no independent review: their checks, criteria and sample projects were written by the agent that wrote the code. The generative steps of the three workflows were carried out once by that agent. No human review of the content is recorded.

## Outstanding gaps

- **Final independent closure of the Phase 5 audit is outstanding,** see above. The agent's own last read-only review found no open finding where the operating system, the interpreter and the framework's installation are trusted and the project's content is not. It is the implementer's review and closes nothing.
- **At GitHub the refusal of the new programs has been seen once only,** on the disposable pull request 15, see above. Beyond that, that they refuse a bad change is shown by tests with a stand-in.
- The auditor's third release condition, a hosted Context7 lookup, has not been run. The owner deferred it for the first preview on 2027-01-01.
- **Phase 4 was tried on small samples only,** never on a real project, and not on macOS, Windows or another processor. Several setups in one repository are not supported.
- **Tests of other projects** run only with pytest, Mocha or `dotnet test`, offline, with the dependencies already on disk.
- There are no CI templates for other projects. The verdict workflow expects the framework in the same repository.
- `rollback` goes back one step, in one clone. If a process is killed while it writes, `check` reports the interrupted action, and `rollback --write` puts files, directories and settings back. If Git itself is killed, its `.git/config.lock` can stay; it is reported and not removed, because it cannot be told from the lock of another Git. A state kept by an earlier version of the framework is named, but not used.
- The Phase 1A and Phase 1B criteria were derived by the implementing agent. The owner approved closing Phase 1B on 2026-12-28; no line-by-line review of the criteria or the code is recorded.
- The Phase 2A, 2B, 3A, 3B and 4 criteria, checks and samples were written by the implementing agent. No line-by-line review of them is recorded.
- Local enforcement can be passed by: `git commit --no-verify`, `SKIP`, another clone, or an edit of the scripts, rules or profile. Removing the `enforcement` section from a profile also removes the gate's demand for evidence, and an approver in the profile is only a name. Nothing runs outside the author's control until GitHub runs the workflows and enforces their result.
- Static analysis covers 15 patterns in Python, JavaScript, TypeScript and C#. No finding is no proof that there is no vulnerability, and policies do not show that a record is genuine.
- Phase 2B was shown on one small application per tool, with one browser build (no Firefox, WebKit, Chrome or Edge), one service (PostgreSQL) and one OpenAPI 3.0 file. GraphQL, YAML descriptions and authentication were not tried.
- Container runs are not isolated from the network, and their tests control the local Docker daemon. An unsafe container is reported after it was created, not prevented.
- Phase 2A was shown on one small module per language. StrykerJS works with Mocha only, without type checking; .NET with one test project and vstest; Python with pytest.
- The workflows' prompt steps are instructions. The verifier re-checks their results; nothing shows that another agent would follow them. GSD Core's subagents were not used, because the directive forbids subagents.
- Codex, Cursor, Gemini CLI, OpenCode and Antigravity are supported from vendor documentation only, for all six integrations.
- No approval of the five Phase 3 criteria in `docs/ROADMAP.md` is recorded; they are proposed. The notes in `verification/acceptance/phase-3a.json` and `phase-3b.json` call them approved, which nothing supports. They were not edited, because that folder changes only by the owner's decision. Whether to approve the five is open.
- No test shows that an agent follows the rules or skills it loads.
- The completion check reads `unittest` output and the result formats of the Phase 2 tools. It accepts a claim only after running everything it cites again; what cannot run is `BLOCKED`. The failing run of a `red_green` requirement stays a record that nothing can repeat. The tests are the project's own and run in the runner's process: whoever writes them decides what they show, and could make them report a false result. `enforce.py`, and the statuses that `ai_evaluation.py` compares, still go by the records. `spec_trace.py` checks that links exist, not that a test really covers its requirement.
- Roadmap criterion 12 stays Partial: under the UAG configuration GSD Core's update check still runs, accepted by the owner as an exception until GSD Core is upgraded. Running any tool directly is outside UAG's enforcement boundary; there OpenSpec's default sends telemetry.
- Dependency licenses were reviewed from each package's declared license, not by reading every license text. The exceptions found are the Claude Agent SDK (proprietary) and `pathspec` (MPL-2.0); see `verification/phase-1-assessment.md`.
- The reusable workflow was never tried in another repository, nor an owner's review that opens the gate. The verdict ran at GitHub for pull requests 8, 9 and 13 in its earlier form, and for 14, 15 and 16 in its Phase 5 form.
- Container and browser tests are not part of CI; `governance/ci-policy.json` says why. For the two samples whose claims rest on them, `examples/integration-validation/service` and `web`, CI checks settings, traceability and records, and reports the runtime check as `LOCAL_ONLY`, `NOT_RUN`. `ci.py runtime` runs them before a release; nothing enforces that step, and a record can be made by hand.
- Trivy has no opinion on Chromium, Semgrep's compiled core and the .NET SDK. They are unassessed, not clean.
- Only the platform named in the evidence records has been tested: Linux x86-64, CPython 3.14, Node 24. The Spec Kit lock holds wheels for that platform only.
- CI runs, but no branch protection is active, and the hook is optional; nothing is enforced independently.
- Evidence can be forged by anyone with write access, and does not cover files that Git ignores.
- Fault injection covers a hand-written list. The Phase 2A mutation tools were run on the samples, not on this repository's own scripts.
- `allowed_skips` in a project's `requirements.json` is new: it lets the completion check accept a named skip with a reason. Without it, a skip is still rejected, and a required test may never be skipped.
- Secret scanning is not comprehensive. `scripts/enforce.py` now runs the pinned Gitleaks on this repository and its whole history, with one exception (above). The older `verify_phase0.py --gitleaks` knows no exceptions and still exits 1 on that line.

## Open blockers

- `enforcement` failed once at GitHub without a finding, see the entry on Semgrep above. If the status becomes required, such a failure blocks a good pull request until the job is repeated.
- For Phase 5: the independent retest, which Codex blocked. The phase stays open until then.
- For Phase 6: the independent retest is also what the proposed criterion 4, "no blocking finding is open, and the owner signs off", waits for.

## Git

- Remote: https://github.com/Faizanpatel10/universal-ai-governance
- Baseline: `7b0e4b299f14cf7044d0a9611aa482034d025b66` (LICENSE and README.md only)
- Phase 0 merge on `main`: `3bffb7ea339af3cc38265ac56d28afd7c89603e1`
- Phase 1A merge on `main`: `5790ccb33755e5d466ee7d8c14d6a76de53e69ab`
- Phase 1B merge on `main`: `b245f1b73cc9240a49bcc8406fef6225ae592176`
- Phase 2A merge on `main`: `1f4c11416b773b83fbad04f1f7dd12e7751c5519`
- Phase 2B merge on `main`: `78e80f6352c566f90694e48ae667b78727198351`
- Phase 3A merge on `main`: `d9a117ccab9d37001f4c551efdd494b1108ac1b2`
- Phase 3B merge on `main`: `8908bc1d48a0f5da03deed54bd9e73f22a95f630`; correction of the verdict: `e3f7a375023e04d3c0373a4c7719fbb1111cb950`
- Last Phase 3B merge on `main`, where Phase 4 starts: `e10cfd972d0d2b6c376a439683939cf5e9ca0127`
- Phase 4 merge on `main`, where Phase 5 starts: `ea7bd16b16825c952a6f06e279470c0da2286ed5`
- Phase 5 remediation merge on `main`: `8bda044b1989c0c70a2808ab6ffcbdf64f0183b8`
- Phase 5 close-out merge on `main`, where Phase 6 starts: `240b780d9b1f26f6af973208274b2269911c2b8a`
- Phase 6 preparation merge on `main`: `e73422c7bcad4138188f8eca7138f469f38d4a29`
- Daily-readiness merge on `main`, where the integration registry starts: `dbe79b669dad0be921d6898e55fdfdb0b4309857`
- Close-out branch: `phase-6/release-closeout`, from that merge, changes two documents only. `git log`, `git tag` and `git ls-remote origin` show the current state.

## Verification evidence

- Phase 6: no evidence record. `verification/phase-6-release.md` is the implementing agent's report, including the checks of the merge `e73422c`. `verification/phase-6-changes.json` lists the changed files apart from `docs/`, `README.md` and the report; `tests/test_phase5_changes.py` refuses any other change against `240b780`.
- Phase 5: no evidence record. `verification/phase-5-remediation.md` is the implementing agent's report, with commands and output; `tests/test_audit_regressions.py` and `tests/test_retest_regressions.py` repeat the findings. `verification/phase-5-changes.json` lists every file that the remediation changed, with its hash. After the merge, on 2027-01-01, `ci.py runtime`, `enforce.py run` and `supply_chain.py run` passed locally on `8bda044`, and GitHub ran it twice, see above. That is the implementing agent's report, not an evidence record.
- Phase 4: `verification/evidence/phase-4/record.json`. It describes the Phase 4 merge and is checked with `python3 scripts/verify_phase4.py --check` in a clean clone of it.
- Remediation of 2026-12-30: `verification/evidence/remediation-2026-12-30/record.json`, the affected checks of Phases 1B, 2A, 2B and 3B only. It replaces no phase record.
- Phase 3B: `verification/evidence/phase-3b/record.json`. It describes the last Phase 3B merge and is checked in a clean clone of it, where exit 3 means current with branch protection open.
- Phase 3A: `verification/evidence/phase-3a/record.json`, unchanged; it describes the Phase 3A merge and is checked in a clean clone of it.
- Phase 2B: `verification/evidence/phase-2b/record.json`, unchanged; it describes the Phase 2B merge and is checked in a clean clone of it.
- Phase 2A: `verification/evidence/phase-2a/record.json`, unchanged; it describes the Phase 2A merge and is checked in a clean clone of it.
- Phase 1B: `verification/evidence/phase-1b/record.json`, unchanged; it describes the Phase 1B merge and is checked in a clean clone of it, where exit 3 means current with the manual criterion open.
- Phase 1A: `verification/evidence/phase-1a/record.json` and `verification/phase-1a-closure.md`, unchanged; they describe the Phase 1A merge and are checked in a clean clone of it.
- Phase 0: `verification/evidence/phase-0/record.json`, checked in a clean clone of the Phase 0 merge.

## Next steps

1. No approval of the four proposed Phase 6 criteria is recorded (`verification/phase-6-release.md`). Approving the preview did not approve them.
2. To publish, as `docs/RELEASING.md` describes, only with the owner's approval: tag `v0.1.0-preview.1` on a commit for exactly which `python3 -I -S scripts/ci.py runtime` printed `PASS`, and publish it as a pre-release. For the merge of the close-out that result is reported to the owner and not recorded here, because recording it would make a new commit.
3. Obtain the independent retest of H1 to H5, M1 to M6 and L1 by an auditor other than the implementer. Codex's was blocked. Findings that stay open are corrected before anything else; a correction of any file needs an updated entry in `verification/phase-6-changes.json`.
   No review of the adapted tests is recorded.
4. If Semgrep's engine ends early at GitHub again, keep its exit code and error output in the result, without weakening the check.
5. Before 2027-03-30: upgrade Semgrep if a release allows `mcp` 1.30.0, and remove the exception. On that day the exception ends and `dependencies` fails.
6. When a Conftest release is built with Go 1.27.5 or later, pin it and review GO-2026-7038 again. When Semgrep allows `mcp` 1.30.0, upgrade it. When any pinned tool is upgraded, check its advisories again. When GSD Core is upgraded, reassess its update-check exception. The exception for the Context7 file hash must stay as long as the old hash is in the history.
7. Optional, at any time: activate branch protection as `03-independent-enforcement/ci/branch-protection.md` describes, then run `verify_phase3b.py` there. Pull requests 8 and 9 stay open and unmerged for that; the owner may close them.

## Daily readiness, S1-01 to S1-05 (merged)

Merged on 2027-01-02 as `dbe79b6`, from the branch `daily-readiness/s1-01-05`. The experimental preview stays what was published; no new release or certification is claimed, and there has been no independent review.

| Item | What changed |
|---|---|
| S1-01 | `workflow_profile.py ownership` gives no step to Superpowers where the profile switches it off |
| S1-02 | `uag.py verify` says when it shortens the output of a check, and `--verbose` shows all of it. Blank lines at the end no longer push the reason out |
| S1-03 | `uag.py detect` names the components of a mixed repository, and says that this is no support for several components |
| S1-04 | `uag.py status` lists the 21 upstreams, what the profile selects and what the cache holds, and runs none of them |
| S1-05 | `uag.py verify` states its scope, and `--json` gives one result for programs. Without the framework the launcher gives one too: `BLOCKED`, exit code 2 |

- Criteria: `verification/acceptance/daily-readiness-s1.json`, derived by the implementing agent after most of the work. They name the deciding tests and the faults in `scripts/fault_inject.py` that prove them, now for every criterion. Those for S1-01, S1-03 and S1-04 came last, with more tests: the earlier ones did not notice some wrong output of `ownership`, `detect` and `status`. The programs were right and were not changed for it.
- `scripts/workflow_profile.py` is one of the programs on which the container and browser records depend, so the records of `STOCK-1` and `SEATS-1` had become stale. Both checks were run again on 2027-01-02, and the claims cite the new records, named `*-daily-readiness`. The earlier records are kept unchanged beside them.
- `verification/phase-6-changes.json` lists every changed and added file outside `docs/`, against the unchanged baseline `240b780`.
- The launcher changed. A project that was set up before gets it with `upgrade`, like any other version.
- No upstream, pin, policy, workflow, earlier criterion, verifier or evidence record was changed.
- The results of the verification are reported to the owner and not recorded here, because recording them would change the files they are about.

## Integration extensibility (not committed)

On the branch `feature/integration-extensibility`, from `dbe79b6`, as changes of the working tree. There has been no independent review.

- **New:** `governance/integration-extensions.json`, empty; `scripts/integration_registry.py` with `check`, `list`, `fetch`, `verify`, `record` and `vendored`; `tests/test_integration_registry.py`; the criteria in `verification/acceptance/integration-extensibility.json`, derived by the implementing agent, each with its tests and planted faults. Guide: `docs/INTEGRATIONS.md`, "Adding an integration".
- **Changed program:** `scripts/ci.py`, by one line: the `profiles` check also checks the new registry. At GitHub it takes effect after a merge, because the programs come from the trusted revision.
- **Unchanged:** `validate_inventory.py`, `upstreams.py`, every lock file and pin, the registry of the 21, policies, workflows, verifiers, earlier criteria and all evidence. None of the programs on which the container and browser records depend was changed, so those records stay current.
- **Decision to review:** an added integration is registered, pinned and verified, but never run. Running one still needs an adapter, a reviewed change of `scripts/`.
- No integration was added. The way from entry to evidence was tried once with four real upstreams, one for each kind of pin, in a throwaway clone; nothing of it is kept here.
- The results of the verification are reported to the owner and not recorded here.

Next steps, each only with the owner's word: review the protected files that the gate names (`E_PROTECTED_CHANGE`); commit; run `ci.py runtime` for exactly that commit; push and open a pull request.
