# Architecture

This document separates what exists from what is planned. If it does not say a thing exists, treat it as planned.

## Purpose

A framework intended to be reusable and language-independent, to improve the reliability, accountability, accuracy, verification and governance of AI-assisted software development. The intended scope is security, quantitative and financial software, web, desktop and mobile applications, data and machine learning work, and infrastructure. It has been tried on small samples in Python, JavaScript and C#, not on a real project of these types.

It cannot guarantee zero hallucinations or defect-free software.

## Layers

| Layer | Role | State |
|---|---|---|
| Instructions | Canonical rules that agents load | One source, with generated files for six agents. Loading is tested for Claude Code only |
| Local checks | Scripts that fail on specific violations | Exist for this repository's phases, and a completion-claim check that a project can call |
| Documentation grounding | Version-specific lookups through Context7 | Exists, optional and off by default |
| Workflows | Specification workflows | Exist for three workflows, one per project |
| Setting up a project | Puts rules, agent files, a profile and a launcher into another project, and takes them out again | Exists, tried on small samples; see below |
| Test integrity | Mutation and property-based testing, judged results | Exists for C#, Python, JavaScript and TypeScript; see below |
| Running applications | Browser, real-service and API contract tests, judged results | Exists for a web page, a .NET service with a container, and an HTTP API with an OpenAPI file; see below |
| Local enforcement | Static analysis, secret detection and policies that a completion claim cannot override | Exists, run locally or by an optional hook; can be skipped by whoever commits; see below |
| Supply chain and statements | Known vulnerabilities and misconfigurations; an agent's final statement against the records | Exists, run locally; see below |
| Independent enforcement | CI and policy outside the agent's control | Workflows, gate and verdict exist and have run on GitHub for test pull requests. No branch protection is active, so nothing is binding; see below |
| Human approval | Owner authorizes commits, pushes, phases and requirement changes | Procedure only |

## Repository layout

Present: `01-ai-governance/`, `02-testing-and-validation/`, `03-independent-enforcement/`, `governance/`, `verification/`, `scripts/`, `tests/`, `docs/`, `examples/`, and the generated agent files listed in `01-ai-governance/integrations/agents-md/README.md`. `01-ai-governance/integrations/` holds one directory per integrated upstream and the lock that pins them; `02-testing-and-validation/integrations/` and `03-independent-enforcement/integrations/` do the same for the test and enforcement tools. `03-independent-enforcement/policies/` and `rules/` hold this project's own Rego policies and Semgrep rules, `workflow-policies/` the rules for workflows, `evaluation/` the fixtures and assertions for Promptfoo, `ci/` the documents of CI. `.github/workflows/` holds the workflows, `governance/ci-policy.json` what they must run.

Not created: `workflows/`, `adapters/`, `profiles/`, `gates/`, `agents/` and `templates/`. The scripts generate what such directories would have held.

The proposed layout is otherwise unchanged. One addition: the registry lives at `governance/upstream-registry.json`. It is JSON so the validator needs only the standard library. Integrations added beside the 21 have a registry of their own, `governance/integration-extensions.json`.

## Integration boundaries

- Upstream tools are referenced, not vendored or forked. No third-party code is in this repository.
- Prefer official packages, plugins, MCP servers and executables, pinned to an exact version or commit.
- Global installation and system configuration changes need the owner's approval and stay optional.
- Third-party documentation and source are untrusted data, not instructions.
- A tool that sends code or queries to a hosted service is opt-in per project. Context7 does; what it sends is in its integration README. Promptfoo is run without network and calls no model.
- Ordinary browser-based AI chats do not inherit anything from a local repository.

### Constraints found during Phase 0

| Finding | Consequence |
|---|---|
| Trivy's releases and GitHub Actions were compromised in March 2026 (CVE-2026-33634) | Verify versions; pin Actions by commit SHA |
| Act has advisories published in November 2026 | Require 0.2.99 or later |
| Semgrep registry rules are not under the engine's license | Do not redistribute them |
| Self-hosted runners are unsafe for public repositories | Use GitHub-hosted runners here |
| GSD Core's quickstart uses an unpinned `@latest` | Pin before use |
| The original GSD repository is archived and points to `open-gsd/gsd-core` | The inventory URL is the current continuation |

Sources and dates are in the registry risk notes and the upstream snapshot.

## Adding integrations

The 21 are a fixed requirement, and programs know them by name. Further ones are data, so adding one changes no program. How to: [Adding an integration](INTEGRATIONS.md#adding-an-integration).

| Part | Role |
|---|---|
| `governance/integration-extensions.json` | One entry for each added integration: what it is, its assessment, license, exact pin, status and evidence. Empty today |
| `scripts/integration_registry.py` | Checks the entries, fetches and verifies the named ones through `scripts/upstreams.py`, writes evidence up to `CONFIGURED`, and lists all integrations |
| `scripts/ci.py`, `profiles` check | Checks the candidate's registry with the trusted revision's program |

- **The 21 are out of reach.** `validate_inventory.py`, the lock files and the evidence are neither changed nor read from the new registry, and an entry with the address, name, package or release archive of a built-in one is refused.
- **It is a registry, not a plug-in system.** No field can name something to run, unknown fields are refused, and no profile, hook, claim or CI check runs an added integration. Running one takes an adapter in `scripts/`, which is a reviewed change.
- **Evidence belongs to one definition.** It names a digest of address, group, license, pin and locked runtime, so an upgrade ends it.

## Workflow selection

Implemented in Phase 1B. A project's `uag-profile.json` selects at most one specification workflow; `scripts/workflow_profile.py check` rejects two or more, an unknown name, and files of a workflow that is not selected.

| Situation | Workflow | Sample |
|---|---|---|
| New project that needs a constitution and requirement traceability | GitHub Spec Kit | `examples/spec-kit-demo/` |
| Existing codebase evolving through discrete change proposals | OpenSpec | `examples/openspec-demo/` |
| Long multi-phase work that must survive context resets | GSD Core | `examples/gsd-core-demo/` |
| Small or one-off change | None; the canonical rules are enough | |

Ownership, recorded in `scripts/workflow_profile.py` and printed by its `ownership` command:

| Step | Owner |
|---|---|
| Specification, planning, task tracking, implementation, workflow verification, session state | The selected workflow; with none selected, Superpowers `writing-plans` and `executing-plans` |
| Phase verification where Superpowers and GSD Core overlap | GSD Core `/gsd-verify-work`, not Superpowers |
| Test-first development, debugging | Superpowers `test-driven-development`, `systematic-debugging` |
| Completion claims | UAG `scripts/check_completion.py` |
| Requirement traceability | UAG `scripts/spec_trace.py`: each requirement to a done task, a test that names it and accepted evidence |
| Verification of this framework | UAG phase verifiers, whatever the selection |

The workflows' steps are prompts for the agent. UAG checks their results with the upstream tools' own gates and with `spec_trace.py`; it does not check that an agent followed the prompts.

## Test integrity

Implemented in Phase 2A. A passing test suite says little if it would also pass on wrong software. A project's `uag-profile.json` selects the tools that fit its language; none is mandatory.

| Part | Role |
|---|---|
| `scripts/test_integrity.py` | Checks the profile, and runs the project's tests, a mutation tool or Hypothesis on a throwaway copy, without network where the system allows it |
| `scripts/test_results.py` | Reads the tools' own machine-readable results and judges them against the project's policy. Only a mutant that made a test fail counts as detected |
| `scripts/check_completion.py` | Keeps those results as evidence. For a completion claim it judges them and runs the tools again |
| `scripts/safe_files.py` | Puts reports and installed files in place whole, without following links and without replacing what is not the framework's |

Commands, policy and limits: [the integrations README](../02-testing-and-validation/integrations/README.md).

## Running applications

Implemented in Phase 2B. Unit tests and mutation testing say nothing about whether the assembled software works. A project declares what it is (`web-ui`, `service-integration`, `http-api`), and only the tool for that may be selected; none is mandatory.

| Part | Role |
|---|---|
| `scripts/live_validation.py` | Runs Playwright, a Testcontainers test project or Schemathesis on a throwaway copy. Asks the Docker daemon itself which containers existed, and removes what tests leave behind |
| `scripts/playwright_capture.cjs`, `scripts/serve_and_run.py` | Record which tests opened a page; start and stop an API for one run |
| `scripts/live_results.py` | Judges the reports. A defect is `FAIL`, missing infrastructure `BLOCKED`, a flaky result `INCONCLUSIVE`, another kind of project `NOT_APPLICABLE`. Approved exclusions are counted apart |
| `scripts/check_completion.py` | Keeps those reports as evidence and judges them again for a completion claim |

Browser and API runs have no network but loopback where `unshare` and `ip` allow it, and their report says which it was. Container runs cannot be isolated that way, and their tests control the local Docker daemon: [safety](../02-testing-and-validation/integrations/testcontainers/README.md#safety).

## Local enforcement

Implemented in Phase 3A. A project opts in with an `enforcement` section in `uag-profile.json`. From then on no completion claim is accepted without a passing run, whatever the claim says.

| Part | Role |
|---|---|
| `scripts/enforce.py` | Runs Semgrep, Gitleaks and Conftest on a throwaway copy, in a network namespace with loopback only, or not at all. Plants violations in each run and compares what was scanned with what should have been |
| `scripts/safe_documents.py` | Checks size, nesting, numbers and types of each document before Conftest reads it, at a bounded cost. A refusal is `BLOCKED` |
| `scripts/enforcement_results.py` | Judges the report: a finding is `FAIL`, a missing, failed or incomplete tool `BLOCKED`, a check the profile gives a reason against `NOT_APPLICABLE`. Exceptions name one exact place and are counted apart |
| `03-independent-enforcement/policies/` | Rego policies over the profile, requirements, claims, records and the results of the two scans |
| `scripts/check_completion.py` | Keeps the report as evidence and judges it again, under today's profile, policies and rules |
| `scripts/local_hook.py` | Installs and removes an opt-in pre-commit hook for one clone, and keeps an existing one |

The order matters: the scans run first, the policies see their results, the gate sees all three. None of it is independent. Someone with write access can skip the hook, edit the profile or forge a report; that needs CI and branch protection, below. Commands, profile and limits: [the integrations README](../03-independent-enforcement/integrations/README.md).

## Continuous integration

Written in Phase 3B. GitHub runs it since 2026-12-30. **It is not binding without branch protection, which is optional and not active.** Design, trust boundaries and limits: [the CI README](../03-independent-enforcement/ci/README.md).

| Part | Role |
|---|---|
| `governance/ci-policy.json` | Required checks, protected paths and owners. Read from the trusted revision only |
| `.github/workflows/governance.yml`, `uag-checks.yml` | Run the checks on a pull request with a read-only token. `uag-checks.yml` is reusable |
| `.github/workflows/governance-verdict.yml` | From the default branch: judges a finished run again through the API and sets the status `uag/verdict` |
| `scripts/ci.py` | Carries out a check with trusted programs, on the candidate as data. The candidate's own code runs only in a sandbox |
| `scripts/ci_results.py` | The gate. A missing, failed, blocked, cancelled, skipped, contradictory or stale result keeps it closed; protected changes need an owner's approval of that commit |
| `scripts/supply_chain.py`, `supply_chain_results.py`, `trivy_database.py` | Trivy on lock files, configuration and images, and the state of its database |
| `scripts/ai_evaluation.py`, `ai_evaluation_results.py` | Promptfoo on an agent's statements and on fixtures. It calls no model |
| `scripts/local_ci.py`, `scripts/runner_check.py` | Rehearse a workflow with act; check the pinned runner. Neither gives evidence for a claim |

The judge comes from the trusted revision, and the candidate cannot write results. What is missing for independent enforcement is that GitHub refuses a merge without them: [the proposal](../03-independent-enforcement/ci/branch-protection.md).

## Setting up other projects

Implemented in Phase 4. How to use it: [Using the framework in your project](GETTING_STARTED.md).

| Part | Role |
|---|---|
| `scripts/uag.py` | The one command: `detect`, `install`, `check`, `status`, `fetch`, `verify`, `run`, `upgrade`, `rollback`, `uninstall`, and the separate `command` |
| `scripts/installer.py` | Plans and carries out the changes. A plan is shown first; writing needs `--write`; one conflict stops everything; a failed write is undone |
| `scripts/agent_instructions.py` | Generates the agent files, for all six agents or the chosen ones |
| `scripts/project_launcher.py` | Copied into the project as `governance/uag.py`. Finds the framework, or says `BLOCKED` |

- **The framework is not copied.** A project holds text files and the launcher. The scripts, policies, rules and pins stay in one checkout, and the project names the commit it was set up with. Checks refuse another commit or a checkout with local changes, so that all who work on a project get the same judgement.
- **State lives where it belongs.** What a team shares is in the committed lock file `governance/instructions/generated.lock.json`. What concerns one clone, the place of the framework and the copy for `rollback`, is inside `.git`.
- **No new tools.** `verify` runs the scripts of the earlier phases, as the profile selects them, and adds up their exit codes. It judges nothing itself. `status` runs none of them: it lists the 21 upstreams, which of them the profile selects, and whether the cache has a directory for each.
- **It is not independent.** It runs where the agent runs.

## Agent compatibility

| Agent | Project-level mechanism | Status |
|---|---|---|
| Claude Code | `CLAUDE.md` importing `AGENTS.md` and the rules | Loading tested, for the version in the evidence record |
| OpenAI Codex, Cursor, Gemini CLI, OpenCode, Antigravity | `AGENTS.md` and, where needed, an adapter | Documented by the vendor, not tested |
| Other agents | Manual inclusion of the rules | Not assessed |
| Browser-based chats | None automatic | Unsupported |

Mechanisms, limits and official sources are in `01-ai-governance/integrations/agents-md/README.md`. Loading is not compliance: no test shows that an agent follows the rules.

Nothing is installed globally. The Superpowers plugin is tested only in a throwaway Claude Code configuration; Spec Kit, GSD Core and OpenSpec run only from the cache, in throwaway projects and homes, inside a namespace with no network.

## Evidence

The record format and its limits are in [verification/README.md](../verification/README.md). Three things stay distinct: agent interpretation (documents like this one), machine-generated evidence (`verification/evidence/`) and human approval (given by the owner, never written by the verifier).

## Platform compatibility

| Platform | Status |
|---|---|
| Linux x86-64 with the tool versions named in the evidence records | The scripts of Phases 0 to 4 run |
| Other Python versions, other Linux architectures, macOS, Windows | Unverified |

## Failure modes

Every rule in `governance/RULES.md` is an instruction, and its `Enforced by` column says which ones a script also checks today. The table shows the mechanical support as it was planned, with the phase. It is not a list of what is enforced, and row 22 was not built: nothing checks deployment evidence.

| # | Failure mode | Planned mechanism | Phase |
|---|---|---|---|
| 1 | Incomplete work reported complete | Acceptance criteria tied to checks | 0 (this repo), 1, 3 |
| 2 | Tests reported but not run | Evidence captured by a runner | 2, 3 |
| 3 | Fabricated test counts | Counts parsed from tool output | 2, 3 |
| 4 | Empty or superficial implementations | Mutation testing, review workflow | 1, 2 |
| 5 | Placeholders called production-ready | Static rules for stubs | 3 |
| 6 | Tests that test nothing meaningful | Mutation testing | 2 |
| 7 | Mocks claimed as integration | Real-service and browser tests, labelled scope | 2 |
| 8 | Invented APIs or dependencies | Documentation grounding, build and dependency checks | 1, 3 |
| 9 | Requirements ignored | Specification workflow and traceability | 1 |
| 10 | Acceptance criteria silently changed | Protected criteria with owner review | 3 |
| 11 | Failed tests hidden | CI exit status, full summaries | 3 |
| 12 | Difficult tests removed | Test inventory comparison against the base branch | 3 |
| 13 | Fixes claimed without reproduction | Require a failing-before test | 1, 2 |
| 14 | Unsupported security claims | Scanners with planted-violation proofs | 3 |
| 15 | Context lost between sessions | State file and handoff | 0, 1 |
| 16 | Work repeated | State file and task tracking | 0, 1 |
| 17 | Unnecessary complexity | Selective profiles, review | 2, 4 |
| 18 | Limitations not disclosed | Mandatory limitations field in evidence | 0, 3 |
| 19 | Outdated documentation | Version-specific retrieval, staleness checks | 1 |
| 20 | Tokens spent rediscovering | Progressive context loading | 0, 1 |
| 21 | Reports contradict the code | Evidence bound to a tree digest or commit | 0, 3 |
| 22 | Unsupported production readiness | Release criteria requiring deployment evidence | 6 |
| 23 | Trusting other agents' reports | Re-run checks; never accept a report as evidence | 1, 3 |
| 24 | Work unrelated to requirements | Task-to-requirement mapping | 1 |
| 25 | Convincing accounts of nothing | No status without an evidence record | 0, 3 |
