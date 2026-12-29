# Project state

Last updated 2026-12-28. This file is a summary. Source code, Git history and evidence override it.

## Current phase

Phase 2B, testing of running applications: authorized by the owner on 2026-12-28 and implemented on the branch `phase-2b/integration-validation`, created from the Phase 2A merge. It covers TEST-11 Playwright, TEST-12 Testcontainers for .NET and TEST-13 Schemathesis. **Nothing from Phase 2B is committed, pushed or merged**; each needs the owner's approval.

Phases 0, 1A, 1B and 2A are merged into `main` and on the official remote:

- Phase 2A was committed as `6daa44e`, pushed and merged on 2026-12-28 as `1f4c11416b773b83fbad04f1f7dd12e7751c5519` (pull request 4).
- Phase 1B was merged on 2026-12-28 as `b245f1b73cc9240a49bcc8406fef6225ae592176` (pull request 3). Phase 1 is closed out by the owner's decision of that day, with the machine verdict `PARTIAL` (P1B-AC28 is manual) and one accepted exception to roadmap criterion 12; it is not a full PASS.

Phases 3 to 6 are **not authorized**.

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
- From the Phase 2A directive: tools are chosen per language (.NET, Python, JavaScript and TypeScript); no project needs all of them. A timeout, an equivalent mutant or an inconclusive result is never reported as a detection.
- From the Phase 1B directive: Spec Kit, GSD Core and OpenSpec are alternatives; a project profile selects at most one, and it owns specification and planning. Superpowers may add testing, debugging and review practices; UAG keeps its own evidence-based verification.

## Completed requirements

- Phase 0: P0.1 to P0.7.
- Phase 1A: the 19 criteria in `verification/acceptance/phase-1a.json`; P1A-AC19 was done by the owner (`verification/phase-1a-closure.md`).
- Phase 1B: the 28 criteria in `verification/acceptance/phase-1b.json`, derived by the implementing agent. The evidence record states the result of each automated one. P1B-AC28 is the owner's manual session check: the owner reported PASS (see above), and the record keeps `NOT_RUN` by design.
- Phase 2A: the 17 criteria in `verification/acceptance/phase-2a.json`, derived by the implementing agent. The evidence record states the result of each.
- Phase 2B: the 17 criteria in `verification/acceptance/phase-2b.json`, derived by the implementing agent. The evidence record states the result of each.
- The agent's assessment of Phase 2 against the five roadmap criteria: `verification/phase-2-assessment.md`.
- The agent's assessment of Phase 1 against the 15 roadmap criteria: `verification/phase-1-assessment.md`.

## Verified implementations

See the evidence records. What exists:

- **Superpowers (GOV-01):** pinned at 7.1.0; `scripts/check_completion.py` is the machine-checked part. Uninstall leftovers are now compared before and after, against the list in its README.
- **AGENTS.md (GOV-05):** `scripts/agent_instructions.py` generates the files of six agents from one source; the source now includes the specification workflow rules.
- **Context7 (GOV-03):** pinned at 4.9.20, optional and off by default.
- **GitHub Spec Kit (GOV-02):** `specify-cli` 1.5.1 from hash-locked wheels in the cache. `examples/spec-kit-demo/` was built from constitution to converge.
- **GSD Core (GOV-04):** `@opengsd/gsd-core` 1.26.0 from a lock file, installed locally only in throwaway copies. `examples/gsd-core-demo/` has two phases, with a pause in the middle of phase 2 and a resume from the saved files; the paused state is kept in `recovery/paused/`.
- **OpenSpec (GOV-06):** `@fission-ai/openspec` 2.4.2 from a lock file. `examples/openspec-demo/` holds a real change to an existing module, with the original kept in `baseline/`.
- **Shared:** `scripts/workflow_profile.py` (one workflow per project, and who owns each step), `scripts/spec_trace.py` (every requirement to a done task, a test that names it and an accepted claim), `scripts/upstreams.py` (now also pip runtimes), `scripts/verify_phase1b.py` (the Phase 1B criteria).

- **Test integrity (TEST-07 to TEST-10):** `scripts/test_integrity.py` checks a project's language profile and runs its tests, a mutation tool or Hypothesis on a copy without network; `scripts/test_results.py` judges the tools' own output; `scripts/check_completion.py` now keeps and judges those results for completion claims. Samples with deliberately broken code and weak tests: `examples/test-integrity/`. Pins: `02-testing-and-validation/integrations/upstreams.lock.json`. `scripts/verify_phase2a.py` runs the Phase 2A criteria.
- **Running applications (TEST-11 to TEST-13):** `scripts/live_validation.py` runs Playwright with a real browser, Testcontainers with a real PostgreSQL server, or Schemathesis against a local API; `scripts/live_results.py` judges the reports; `scripts/check_completion.py` accepts them as evidence. A project declares its capabilities in `uag-profile.json`. Samples and deliberate defects: `examples/integration-validation/`. Pins: `02-testing-and-validation/integrations/upstreams-2b.lock.json`. `scripts/verify_phase2b.py` runs the Phase 2B criteria.

In the registry these thirteen are `INTEGRATED` with verification `NOT_RUN`. None is `VERIFIED`: that is a separate owner decision.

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

Two AI reviews covered Phase 0. Phases 1A to 2B have had no independent review: their checks, criteria and sample projects were written by the agent that wrote the code. The generative steps of the three workflows were carried out once by that agent. No human review of the content is recorded.

## Outstanding gaps

- The Phase 1A and Phase 1B criteria were derived by the implementing agent. The owner approved closing Phase 1B on 2026-12-28; no line-by-line review of the criteria or the code is recorded.
- The Phase 2A and 2B criteria, checks and samples were written by the implementing agent. No line-by-line review of them is recorded.
- Phase 2B was shown on one small application per tool, with one browser build (no Firefox, WebKit, Chrome or Edge), one service (PostgreSQL) and one OpenAPI 3.0 file. GraphQL, YAML descriptions and authentication were not tried.
- Container runs are not isolated from the network, and their tests control the local Docker daemon. An unsafe container is reported after it was created, not prevented.
- Phase 2A was shown on one small module per language. StrykerJS works with Mocha only, without type checking; .NET with one test project and vstest; Python with pytest.
- The workflows' prompt steps are instructions. The verifier re-checks their results; nothing shows that another agent would follow them. GSD Core's subagents were not used, because the directive forbids subagents.
- Codex, Cursor, Gemini CLI, OpenCode and Antigravity are supported from vendor documentation only, for all six integrations.
- No test shows that an agent follows the rules or skills it loads.
- The completion check reads `unittest` output and the result formats of the Phase 2 tools, and accepts a hand-written record with a matching log. `spec_trace.py` checks that links exist, not that a test really covers its requirement.
- Roadmap criterion 12 stays Partial: under the UAG configuration GSD Core's update check still runs, accepted by the owner as an exception until GSD Core is upgraded. Running any tool directly is outside UAG's enforcement boundary; there OpenSpec's default sends telemetry.
- Dependency licenses were reviewed from each package's declared license, not by reading every license text. The exceptions found are the Claude Agent SDK (proprietary) and `pathspec` (MPL-2.0); see `verification/phase-1-assessment.md`.
- The 8 other registry entries are not assessed.
- Only the platform named in the evidence records has been tested: Linux x86-64, CPython 3.14, Node 24. The Spec Kit lock holds wheels for that platform only.
- No CI, hooks or branch protection; nothing is enforced independently.
- Evidence can be forged by anyone with write access, and does not cover files that Git ignores.
- Fault injection covers a hand-written list. The Phase 2A mutation tools were run on the samples, not on this repository's own scripts.
- `allowed_skips` in a project's `requirements.json` is new: it lets the completion check accept a named skip with a reason. Without it, a skip is still rejected, and a required test may never be skipped.
- Secret scanning is not comprehensive. The pinned Gitleaks 8.30.1 was rerun for Phase 1B on 2026-12-27 and for Phase 2B on 2026-12-29. Both times it exits 1 on one known false positive, a public file hash in `01-ai-governance/integrations/upstreams.lock.json`, in the files and in the history; the files of Phases 1B, 2A and 2B gave no findings. It is not suppressed.

## Open blockers

- None. Committing, pushing and merging Phase 2B and starting Phase 3 each need the owner's approval.

## Git

- Remote: https://github.com/Faizanpatel10/universal-ai-governance
- Baseline: `7b0e4b299f14cf7044d0a9611aa482034d025b66` (LICENSE and README.md only)
- Phase 0 merge on `main`: `3bffb7ea339af3cc38265ac56d28afd7c89603e1`
- Phase 1A merge on `main`: `5790ccb33755e5d466ee7d8c14d6a76de53e69ab`
- Phase 1B merge on `main`: `b245f1b73cc9240a49bcc8406fef6225ae592176`
- Phase 2A merge on `main`: `1f4c11416b773b83fbad04f1f7dd12e7751c5519`
- Working branch: `phase-2b/integration-validation`, created from the Phase 2A merge. `git log` and `git ls-remote origin` show the current state.

## Verification evidence

- Phase 2B: `verification/evidence/phase-2b/record.json`. Confirm it still applies with `python3 scripts/verify_phase2b.py --check`.
- Phase 2A: `verification/evidence/phase-2a/record.json`, unchanged; it describes the Phase 2A merge and is checked in a clean clone of it.
- Phase 1B: `verification/evidence/phase-1b/record.json`, unchanged; it describes the Phase 1B merge and is checked in a clean clone of it, where exit 3 means current with the manual criterion open.
- Phase 1A: `verification/evidence/phase-1a/record.json` and `verification/phase-1a-closure.md`, unchanged; they describe the Phase 1A merge and are checked in a clean clone of it.
- Phase 0: `verification/evidence/phase-0/record.json`, checked in a clean clone of the Phase 0 merge.

## Next steps

1. `python3 scripts/verify_phase2b.py --check` should print EVIDENCE CURRENT.
2. Owner reviews Phase 2B, in particular the criteria, the samples and `verification/phase-2-assessment.md`, and decides on committing, pushing and merging.
3. After an approved commit, `--check` is enough if no file changed; otherwise rerun `python3 scripts/verify_phase2b.py --cache DIR --state committed`.
4. When GSD Core is upgraded, reassess its update-check exception. When StrykerJS, Mocha, Playwright, Testcontainers or Schemathesis is upgraded, check the advisories again; the pinned browser and PostgreSQL image age fastest.
5. Phase 3 needs separate authorization and approved criteria.
