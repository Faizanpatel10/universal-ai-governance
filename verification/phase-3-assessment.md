# Phase 3 assessment

Written by the implementing agent on 2026-12-30. This is an interpretation, not machine-generated evidence and not the owner's approval. The machine results are in `evidence/phase-3a/record.json` (at the Phase 3A merge) and `evidence/phase-3b/record.json`; if this file and a record disagree, the record is right.

**Phase 3 is not complete.** Its tools work locally. Its purpose, enforcement outside the agent's control, is written but not in force.

| # | Roadmap criterion for Phase 3 | Assessment | Shown by |
|---|---|---|---|
| 1 | Each gate is pinned and a planted violation makes it exit non-zero | Met locally for all eight tools. Trivy's database cannot be pinned; it is hashed, dated and expires | P3A-AC05 to AC10, P3B-AC05 to AC12 |
| 2 | Any failing gate fails the pipeline, demonstrated on a branch | Shown at GitHub on 2026-12-30: a planted failing test gave a failed gate and `uag/verdict` failure, a compliant change gave success; see `docs/PROJECT_STATE.md`. Nothing blocks a merge until criterion 3 is met | P3B-AC11 locally; P3B-AC16, by its record |
| 3 | The owner configures branch protection and required review, confirmed through the GitHub API | **Open.** A proposal exists; nothing is active | P3B-AC14 for the proposal; P3B-AC17 `NOT_RUN` |
| 4 | CI produces evidence tied to the commit SHA | Shown at GitHub on 2026-12-30. Results carry commit, tree, trusted commit, policy hash and run, and the gate refuses others. GitHub's runs of 2026-12-30 produced such results; they are kept there for 30 days, not here | P3B-AC11 locally; P3B-AC16, by its record |
| 5 | A secret scanner runs over the full history | Met, with one documented exception | P3A-AC09, AC10, repeated in P3B-AC03 |

## Decisions for the owner

1. **Known vulnerabilities**: decided on 2026-12-30. The findings were remediated, and one in Semgrep's `mcp` is excepted until 2027-03-30: [EXCEPTIONS.md](../03-independent-enforcement/integrations/EXCEPTIONS.md).
2. **Branch protection, a second identity for the agent, and its credentials**: [the proposal](../03-independent-enforcement/ci/branch-protection.md).
3. **The wording of two criteria**: decided on 2026-12-30, below.

## Amended criteria P3B-AC02 and P3B-AC19

Both required files and registry entries of earlier phases to be unchanged, which the authorized remediation contradicts. The owner approved narrow amendments on 2026-12-30.

- They accept only what [`phase-3b-authorized-changes.json`](acceptance/phase-3b-authorized-changes.json) lists: two upstream locks, files of two samples, and the entries GOV-06 and TEST-12, each with its hash before and after.
- The verifier holds the hash of that list and refuses a list that names a verifier, a criterion, stored evidence or an earlier record.
- An unlisted change, a further change of a listed file, and a missing one all fail. Both entries must still cite all their earlier evidence.
- The evidence of Phases 0 to 3A is unchanged and is still checked in clean clones of their merges.

## What this does not show

- **`INTEGRATED` is not `VERIFIED`.** The registry keeps all eight at `INTEGRATED` with verification `NOT_RUN`.
- The runner executed jobs from a stand-in service. act is not GitHub.
- The evaluation judged recorded answers. No model was evaluated, and no tool here prevents hallucinations.
- Adapters, fixtures, attacks and verifier share an author. Attacks nobody thought of were not tried.
- One platform: Linux x86-64.
