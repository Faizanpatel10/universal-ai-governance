# Phase 2 assessment

Written by the implementing agent on 2026-12-28. This is an interpretation, not machine-generated evidence and not the owner's approval. The machine results are in `evidence/phase-2a/record.json` (at the Phase 2A merge) and `evidence/phase-2b/record.json`; if this file and a record disagree, the record is right.

| # | Roadmap criterion for Phase 2 | Assessment | Shown by |
|---|---|---|---|
| 1 | Each tool has an isolated fixture where the correct version passes and a broken one is caught, with both exit codes | Met for all seven tools, with one limit: the Testcontainers sample runs on a copy with disposable containers, but with access to the host's network and Docker daemon | P2A-AC06 to AC09, P2B-AC06 to AC08 |
| 2 | The result collector never reports PASS for missing, skipped or zero tests, and tests prove it | Met for the supported result formats. An approved exclusion can stand beside passed tests; it is counted apart and cannot satisfy a requirement | P2A-AC10, AC15, AC16, P2B-AC10, AC11, AC15, AC16 |
| 3 | A profile selects only tools that apply to the declared project type | Met, by language for TEST-07 to TEST-10 and by capability for TEST-11 to TEST-13 | P2A-AC11, P2B-AC12 |
| 4 | Every tool is pinned to an exact version | Met, with hashes, including the browser and the service image | P2A-AC05, P2B-AC05 |
| 5 | Anything that cannot run on the owner's system is recorded BLOCKED with the reason | Met. All seven tools ran on the owner's system, so nothing had to be recorded; missing parts were tried on purpose | P2A-AC12, P2B-AC09 |

## Accepted exceptions

Two StrykerJS timeouts in `examples/test-integrity/javascript`, accepted by the owner for that sample only. Both mutants make a loop endless. They are reported as timeouts and not as killed.

## Security scan

The pinned Gitleaks 8.30.1 ran on 2026-12-29 through `run_gitleaks` in `scripts/verify_phase0.py`, which first confirmed that it detects a planted token. It had no network access. The archive and the binary matched the recorded SHA-256 values.

| Scope | Exit code | Findings |
|---|---|---|
| Tracked, staged and untracked files | 1 | 2: the same line, in its working and staged copies |
| Full Git history | 1 | 1: the same line, committed in Phase 1A |

The line is the Phase 1A false positive described in `phase-1-assessment.md`, a public file hash. No ignore rule was added, and the Phase 2A and 2B files gave no findings. This scan is not one of the Phase 2B criteria, and no finding does not prove that there is no secret.

## What this does not show

- **`INTEGRATED` is not `VERIFIED`.** The registry keeps all seven at `INTEGRATED` with verification `NOT_RUN`.
- The samples are small and were written by the agent that wrote the adapters. No real project has used them.
- One platform: Linux x86-64. One browser build, one service, one API description.
- Nothing enforces a run. The checks work when somebody starts them; that is the subject of Phase 3.
- The tools show whether the software does what its tests and its API description say, not whether those are right.
