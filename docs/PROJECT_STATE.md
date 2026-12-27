# Project state

Last updated 2026-12-27. This file is a summary. Source code, Git history and evidence override it.

## Current phase

Phase 1A, core AI governance: implemented and closed out on 2026-12-27. The owner authorized one local commit if every mandatory criterion passes; `git log` shows whether it exists. Nothing from Phase 1A was pushed or merged when this was written. It covers GOV-01 Superpowers, GOV-05 AGENTS.md and GOV-03 Context7 only.

Phase 0 is merged into `main`. **Phase 1 is not complete.** Phase 1B and Phases 2 to 6 are **not authorized**.

## Approved decisions

- Exactly 21 upstream repositories in groups of 6, 7 and 8.
- Original framework code is MIT licensed. The existing LICENSE stays unchanged.
- The repository is public.
- Upstream tools are referenced, not copied.
- No commit, push, merge, release, deployment or global installation without owner approval.
- The 15 Phase 1 criteria in `docs/ROADMAP.md` were approved on 2026-12-26, and Phase 1A was authorized the same day.

## Completed requirements

Phase 0: P0.1 to P0.7. Phase 1A: the 19 criteria in `verification/acceptance/phase-1a.json`. The evidence record states the result of the automated ones. P1A-AC19 is manual: the owner reported doing it on 2026-12-27, recorded in `verification/phase-1a-closure.md`. The machine record still says `NOT_RUN` for it, and `PARTIAL` overall, by design.

## Verified implementations

See the evidence records. What exists:

- **Superpowers:** pinned at 7.1.0, tested in a throwaway Claude Code configuration, with `scripts/check_completion.py` as the machine-checked part and `examples/verification-demo/` as the demonstration.
- **AGENTS.md:** `scripts/agent_instructions.py` generates the files of six agents from one source, detects drift, and installs into existing projects without overwriting.
- **Context7:** pinned at 4.9.20, optional and off by default. `scripts/context7_lookup.py` reports GROUNDED or NOT_GROUNDED.
- **Shared:** `scripts/upstreams.py` fetches and verifies the pins, and `scripts/verify_phase1a.py` runs the Phase 1A criteria.

In the registry these three are `INTEGRATED` with verification `NOT_RUN`. None is `VERIFIED`: that waits for the full Phase 1 verification.

## Review so far

Two reviews on 2026-12-26 covered Phase 0. Both were done by AI agents, and the second agent also fixed what it found. Phase 1A has had no independent review. Its checks were written by the agent that wrote the code. On 2026-12-27 an AI agent compared the 19 criteria with the approved Phase 1 criteria; the result is in `verification/phase-1a-closure.md`. The owner's session check was not a review of the code. No human review of the content is recorded.

## Outstanding gaps

- The Phase 1A criteria were derived by the implementing agent. An AI agent reviewed them; no review by the owner is recorded.
- No criterion compares files before and after uninstalling Superpowers. The leftovers in its README were observed once, by hand.
- Codex, Cursor, Gemini CLI, OpenCode and Antigravity are supported from vendor documentation only. None was run.
- No test shows that an agent follows the rules or skills it loads.
- The completion check reads only `unittest` output, and accepts a hand-written record with a matching log.
- An agent connected to Context7 writes its own questions. Keeping project content out of them is an instruction, not a control.
- The licenses of Context7's npm dependencies have not been reviewed one by one.
- The 18 other registry entries are not assessed.
- Only the platform named in the evidence records has been tested.
- No CI, hooks or branch protection; nothing is enforced independently.
- Evidence can be forged by anyone with write access, and does not cover files that Git ignores.
- Fault injection covers a hand-written list. No mutation tool has been run.
- Secret scanning is not comprehensive. Gitleaks was run separately for Phase 1A and exits 1 on one false positive, a public file hash in `upstreams.lock.json`. It is not suppressed, so a Phase 3 gate must deal with it.

## Open blockers

- None for Phase 1A. Pushing it, merging it and starting Phase 1B each need the owner's approval.

## Git

- Remote: https://github.com/Faizanpatel10/universal-ai-governance
- Baseline: `7b0e4b299f14cf7044d0a9611aa482034d025b66` (LICENSE and README.md only)
- Phase 0 merge on `main`: `3bffb7ea339af3cc38265ac56d28afd7c89603e1`
- Working branch: `phase-1a/core-ai-governance`, created from that merge. `git log` and `git ls-remote origin` show the current state.

## Verification evidence

- Phase 1A: `verification/evidence/phase-1a/record.json`. Confirm it still applies with `python3 scripts/verify_phase1a.py --check`. Exit 3 means current, with the open criteria listed.
- Phase 1A, by hand: `verification/phase-1a-closure.md` holds the owner's session check, the Gitleaks run and the criteria review.
- Phase 0: `verification/evidence/phase-0/record.json`, which describes the Phase 0 merge. The Phase 1A verifier checks it in a clean clone of that merge.

## Next steps

1. Owner reviews the Phase 1A changes, `verification/acceptance/phase-1a.json` and `verification/phase-1a-closure.md`, and decides whether to push and merge. `python3 scripts/verify_phase1a.py --check` shows whether the evidence still applies.
2. Owner separately authorizes Phase 1B: GOV-02, GOV-04 and GOV-06, criteria 4 and 5, and which tool owns planning and verification where Superpowers and GSD Core overlap.
