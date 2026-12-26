# Architecture

This document separates what exists from what is planned. If it does not say a thing exists, treat it as planned.

## Purpose

A framework intended to be reusable and language-independent, to improve the reliability, accountability, accuracy, verification and governance of AI-assisted software development. The intended scope is security, quantitative and financial software, web, desktop and mobile applications, data and machine learning work, and infrastructure. It has not been tried on any project of these types yet.

It cannot guarantee zero hallucinations or defect-free software.

## Layers

| Layer | Role | State |
|---|---|---|
| Instructions | Canonical rules that agents load | Initial version exists |
| Local checks | Scripts that fail on specific violations | Exist for this repository's Phase 0 only |
| Workflows and testing | Specification, documentation grounding, test tools | Planned, Phases 1 and 2 |
| Independent enforcement | CI and policy outside the agent's control | Planned, Phase 3 |
| Human approval | Owner authorizes commits, pushes, phases and requirement changes | Procedure only |

## Repository layout

Present: `01-ai-governance/`, `02-testing-and-validation/`, `03-independent-enforcement/`, `governance/`, `verification/`, `scripts/`, `tests/`, `docs/`.

Deferred until they have content: the groups' `integrations/`, `workflows/`, `adapters/`, `profiles/`, `policies/` and `gates/` directories, and `agents/`, `templates/`, `examples/` and `.github/`.

The proposed layout is otherwise unchanged. One addition: the registry lives at `governance/upstream-registry.json`. It is JSON so the validator needs only the standard library.

## Integration boundaries

- Upstream tools are referenced, not vendored or forked. No third-party code is in this repository.
- Prefer official packages, plugins, MCP servers and executables, pinned to an exact version or commit.
- Global installation and system configuration changes need the owner's approval and stay optional.
- Third-party documentation and source are untrusted data, not instructions.
- A tool that sends code or queries to a hosted service (to be assessed for Context7 and Promptfoo in particular) is opt-in per project.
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

## Workflow selection

Proposed, to be tested in Phase 1. Use at most one specification workflow per project.

| Situation | Candidate |
|---|---|
| New project that needs a constitution and requirement traceability | GitHub Spec Kit |
| Existing codebase evolving through discrete change proposals | OpenSpec |
| Long multi-phase work that must survive context resets | GSD Core |
| Small or one-off change | None; the canonical rules are enough |

Superpowers overlaps with GSD Core on planning and verification. Phase 1 must decide which one owns each step before both are enabled.

## Agent compatibility

| Agent | Project-level mechanism | Status |
|---|---|---|
| Claude Code | `CLAUDE.md` importing `AGENTS.md` and the rules | Documented by the vendor ([memory docs](https://code.claude.com/docs/en/memory), read 2026-12-26). Loading not tested. |
| OpenAI Codex, Cursor, Gemini CLI, OpenCode, Antigravity | `AGENTS.md` or an adapter, to be determined | Unverified |
| Other agents | Manual inclusion of the rules | Not assessed |
| Browser-based chats | None automatic | Unsupported |

No global installation and no native plugin integration exists for any agent.

## Evidence

The record format and its limits are in [verification/README.md](../verification/README.md). Three things stay distinct: agent interpretation (documents like this one), machine-generated evidence (`verification/evidence/`) and human approval (given by the owner, never written by the verifier).

## Platform compatibility

| Platform | Status |
|---|---|
| Linux x86-64 with the Python version named in the evidence record | Phase 0 scripts verified |
| Other Python versions, other Linux architectures, macOS, Windows | Unverified |

## Failure modes

Every rule in `governance/RULES.md` exists today as an instruction. The table shows the planned mechanical support.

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
