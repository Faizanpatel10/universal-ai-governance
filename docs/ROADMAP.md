# Roadmap and acceptance criteria

Phases run one at a time and each stops for owner review. Phase 1 is split into 1A and 1B. Phase 1A is merged; Phase 1B was closed out and merged on 2026-12-28. Phase 2 is split into 2A and 2B; Phase 2A was merged on 2026-12-28; Phase 2B was merged on 2026-12-29. Phase 3 is split into 3A and 3B; Phase 3A was merged on 2026-12-30; Phase 3B was merged on 2026-12-30 with branch protection open, which the owner has made an optional future configuration. Phase 4 was merged on 2026-12-31. Phase 5 is open: an independent audit was made of the Phase 4 merge, its findings were remediated and merged on 2027-01-01, and the independent retest is outstanding. The owner started Phase 6 on 2027-01-01. Deliverables come from the owner's directive. The owner approved the 15 Phase 1 criteria on 2026-12-26. The owner approved the five Phase 2 criteria on 2026-12-28. The owner started Phase 4 on 2026-12-31 according to this roadmap. The owner authorized the audit and the remediation of its findings on 2026-12-31. **Acceptance criteria for Phases 3, 5 and 6 are proposals. No approval of them is recorded.**

## Phase 0: Repository foundation

Authorized. Criteria: [verification/acceptance/phase-0.json](../verification/acceptance/phase-0.json), derived from the directive by the implementing agent and awaiting owner review. Result: `verification/evidence/phase-0/record.json`.

## Phase 1: AI governance

Deliverables: integrations or adapters for GOV-01 to GOV-06, canonical rules, agent-specific instruction generation, documentation grounding, specification-driven workflow, persistent context and handoff, verification-before-completion workflow.

- **Phase 1A**, authorized 2026-12-26: GOV-01 Superpowers, GOV-05 AGENTS.md and GOV-03 Context7. Criteria: [verification/acceptance/phase-1a.json](../verification/acceptance/phase-1a.json), which maps each check to the criteria below and says what it does not cover. Result: `verification/evidence/phase-1a/record.json`.
- **Phase 1B**, authorized 2026-12-27: GOV-02 GitHub Spec Kit, GOV-04 GSD Core and GOV-06 OpenSpec, and the open Phase 1 items. Criteria: [verification/acceptance/phase-1b.json](../verification/acceptance/phase-1b.json), which covers Phase 1 as a whole. Result: `verification/evidence/phase-1b/record.json`. The agent's assessment against the 15 criteria below: [verification/phase-1-assessment.md](../verification/phase-1-assessment.md).

Phase 1 is complete only when all 15 criteria pass for all six.

Approved criteria:

1. Research: for each of GOV-01 to GOV-06 the registry records a dated, sourced finding for every assessment field: installation methods, platforms and languages, coding agents, external services, free and paid limits, compatibility, risks, overlap and integration strategy.
2. Integration: each of the six is integrated or adapted at an exact version or commit, and a recorded run exercises the real upstream, not a mock. Leaving one out needs a written technical reason and the owner's explicit approval, and it is then reported as `NOT_APPLICABLE` or `BLOCKED`, never as passed.
3. Broken integrations are noticed: for each integration, removing or breaking the upstream makes its check fail.
4. Specification workflow: GitHub Spec Kit, OpenSpec and GSD Core are each run from start to finish on a separate sample project, from requirement through plan and implementation to verification. Every requirement traces to a task, a test and evidence, and an untraced requirement makes the check fail.
5. Workflow selection: a project profile enables at most one specification workflow, and enabling two is rejected. Which tool owns planning and verification is recorded wherever Superpowers and GSD Core overlap.
6. Unsupported completion claims: the verification-before-completion check rejects a claim with no evidence, a non-zero exit code, zero or skipped tests, stale evidence, or evidence for another requirement or commit, and accepts a genuine one.
7. Generated agent files: they come from the canonical rules, and a check fails when one is stale or edited by hand.
8. Agent compatibility: a behaviour test shows that Claude Code loads the rules. Every other target agent is labelled tested, documented only or unverified, citing current official documentation.
9. Documentation grounding: one lookup pinned to a library version is recorded. When the service is unavailable the result says "not grounded" instead of guessing, and an invented API is flagged.
10. Session recovery: a fresh session, given only the repository, states the phase, gaps and next steps correctly.
11. Installation safety: install scripts are reviewed before they run, with version and hash recorded. Installation stays inside an isolated project, and a before-and-after comparison shows no change to global or system configuration. Uninstalling leaves only documented differences.
12. External data exposure: for each tool that uses the network, what is sent, to whom, under which terms and with which credentials is recorded. Hosted services are off by default, and a test with a planted marker shows that the default configuration sends no project content.
13. Licensing and attribution: obligations are reviewed for the exact version used, including templates and generated files copied into projects. A check fails when third-party material is present without its notice.
14. Verification across commits: evidence can be checked before a commit, after it, after a merge and in a fresh full clone, and changed content is rejected as stale each time. The Phase 0 guarantees that still apply keep passing.
15. Platforms: every operating system and runtime version claimed as supported has a recorded run. All others are marked unverified.

## Phase 2: Testing and validation

Deliverables: integrations for TEST-07 to TEST-13, language profiles, mutation, property-based, browser, real-service and API contract testing, result collection, fault-injection fixtures.

- **Phase 2A**, authorized 2026-12-28: TEST-07 Stryker.NET, TEST-08 Mutmut, TEST-09 StrykerJS and TEST-10 Hypothesis, language profiles and result validation. Criteria: [verification/acceptance/phase-2a.json](../verification/acceptance/phase-2a.json), which maps each check to the criteria below. Result: `verification/evidence/phase-2a/record.json`.
- **Phase 2B**, authorized 2026-12-28: TEST-11 Playwright, TEST-12 Testcontainers for .NET and TEST-13 Schemathesis, and one completion gate for all results. Criteria: [verification/acceptance/phase-2b.json](../verification/acceptance/phase-2b.json). Result: `verification/evidence/phase-2b/record.json`. The agent's assessment of Phase 2 against the five criteria below: [verification/phase-2-assessment.md](../verification/phase-2-assessment.md).

Approved criteria:

1. Each tool has an isolated fixture where the correct version passes and a broken version is caught, with both exit codes recorded.
2. The result collector never reports PASS for missing, skipped or zero tests, and tests prove it.
3. A profile selects only tools that apply to the declared project type.
4. Every tool is pinned to an exact version.
5. Anything that cannot run on the owner's system is recorded BLOCKED with the reason.

## Phase 3: Independent enforcement

Deliverables: integrations for ENF-14 to ENF-21, verification gates, CI templates, policies, static analysis, secret and vulnerability scanning, optional AI evaluation, failure propagation, evidence collection.

- **Phase 3A**, authorized 2026-12-29: ENF-14 pre-commit, ENF-17 Conftest, ENF-18 Semgrep and ENF-19 Gitleaks, run locally. Criteria: [verification/acceptance/phase-3a.json](../verification/acceptance/phase-3a.json), which maps each check to criteria 1 and 5 below. Result: `verification/evidence/phase-3a/record.json`.
- **Phase 3B**, authorized 2026-12-30: ENF-15 GitHub Actions Runner, ENF-16 Act, ENF-20 Trivy and ENF-21 Promptfoo, CI, and a proposal for branch protection and required review. Criteria: [verification/acceptance/phase-3b.json](../verification/acceptance/phase-3b.json). Result: `verification/evidence/phase-3b/record.json`. GitHub has run the workflows (P3B-AC16). **Criterion 3 below stays open**: the owner decided on 2026-12-31 that branch protection is an optional future configuration, and P3B-AC17 stays `NOT_RUN`. The agent's assessment: [verification/phase-3-assessment.md](../verification/phase-3-assessment.md).

Proposed criteria. No approval of these five is recorded. The notes in `verification/acceptance/phase-3a.json` and `phase-3b.json` call them approved; nothing supports that. The notes were left as they are, because files in that folder change only by the owner's decision. What the owner approved for Phase 3 is listed with dates in [PROJECT_STATE.md](PROJECT_STATE.md).

1. Each gate is pinned and a planted violation makes it exit non-zero.
2. Any failing gate fails the pipeline, demonstrated on a branch.
3. The owner configures branch protection and required review for the verifier, criteria, required inventory and workflows, confirmed through the GitHub API.
4. CI produces evidence tied to the commit SHA.
5. A secret scanner runs over the full history.

## Phase 4: Universal integration

Deliverables: installation and onboarding, project-type detection or configuration, agent adapters, selective installation, verification commands, initialization, existing-project integration, configuration validation, upgrades, uninstall and rollback.

Started by the owner on 2026-12-31. Criteria: [verification/acceptance/phase-4.json](../verification/acceptance/phase-4.json), which maps each check to the criteria below. Result: `verification/evidence/phase-4/record.json`. How to use it: [GETTING_STARTED.md](GETTING_STARTED.md).

Criteria:

1. Install into and uninstall from a clean sample project, leaving only documented differences.
2. Integration into an existing project never overwrites a file without approval.
3. Global installation is separate, explicit and optional.
4. Upgrade and rollback are demonstrated.

## Phase 5: Hostile audit

Deliverables: adversarial audit of fake-completion detection, missing implementations, broken gates, tampered reports, skipped tests, weak suites, stale results, policy changes, dependency claims, security, licensing, agent compatibility, installation, portability and session recovery.

The audit is done and found twelve defects. The implementing agent's remediation, finding by finding: [verification/phase-5-remediation.md](../verification/phase-5-remediation.md). It was merged on 2027-01-01. The independent retest was blocked, so no finding is closed and the phase stays open.

Proposed criteria:

1. The auditor did not implement what is audited.
2. Each area is attacked with a reproducible case against an isolated example.
3. Findings are recorded before fixes, and none is closed without rerunning its reproduction.

## Phase 6: Release readiness

Deliverables: reproducible installation, verified integration matrix, user and developer documentation, contribution guidelines, security policy, license review, end-to-end demonstrations, known limitations, final independent verification.

Started by the owner on 2027-01-01, to prepare a first public preview, not a certification. The implementing agent's report, criterion by criterion: [verification/phase-6-release.md](../verification/phase-6-release.md). The final independent verification has not been made.

Proposed criteria:

1. Installation and verification reproduce on a clean machine.
2. Every "verified" cell in the integration matrix links to evidence.
3. License and attribution review is complete.
4. No blocking finding is open, and the owner signs off.
