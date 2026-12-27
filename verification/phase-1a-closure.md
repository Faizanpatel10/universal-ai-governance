# Phase 1A closure record

Written on 2026-12-27 by the implementing agent at the owner's request. It is not produced by the verifier. The machine-generated results are in `evidence/phase-1a/record.json`.

## 1. Owner-performed check: P1A-AC19

**Result: done by the owner, who reported it as successful on 2026-12-27.** This is a human observation, written down here by the agent from the owner's message. It is not an automated test, not an independent review, and not a review of the code or criteria. The agent did not witness it.

The owner reported:

1. A fresh Claude Code session detected `CLAUDE.md`, `AGENTS.md` and `governance/RULES.md` through `/memory`.
2. A separate fresh session, started with `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, correctly recovered the project phase, integration statuses, outstanding gaps and next steps from the repository files.

The report included no transcript and did not state the Claude Code version. The observations were made before the closure edits of the same day. They cover Claude Code only, and do not show that an agent follows the rules it loads.

The verifier still records P1A-AC19 as `NOT_RUN`, and its verdict as `PARTIAL`, because the criterion says it never reports this check as passed. Neither the verifier nor the criterion was changed.

## 2. Gitleaks

Run separately on 2026-12-27, because `verify_phase1a.py` does not run Gitleaks. The owner authorized it. The Linux x86-64 binary of release 8.30.1 was downloaded to a temporary directory. The archive and the binary matched the SHA-256 values recorded in `scripts/verify_phase0.py`. It ran through `run_gitleaks` in that script, which first confirmed that it finds a planted token, and ran it without network access. Nothing was installed.

| Scope | Exit code | Findings |
|---|---|---|
| Tracked, staged and untracked files | 1 | 1 |
| Full Git history, before the Phase 1A commit | 0 | 0 |

**The finding is a false positive.** Rule `generic-api-key` matched `01-ai-governance/integrations/upstreams.lock.json`, line 63. The value is the SHA-256 of the public file `dist/lib/api.js` in the pinned Context7 package, and it equals the hash computed from the verified package. The rule reacts to `api` in the file name beside a long hexadecimal value.

No ignore rule was added, so Gitleaks still exits 1 here, and will report the same line in the history once it is committed. A Phase 3 secret-scanning gate has to deal with it. Gitleaks is not one of the 19 criteria. No finding is not proof that there is no secret.

## 3. Review of the 19 criteria against the approved Phase 1 criteria

Done by an AI agent, not by the owner and not independently. "Phase 1A scope" means GOV-01, GOV-03 and GOV-05 only.

| Phase 1 criterion | Phase 1A criteria | Finding for the Phase 1A scope |
|---|---|---|
| 1 Research | AC03 | Covered. The check confirms that each finding is dated, not that it is sourced or right. The overlap and strategy findings are the agent's judgement. |
| 2 Integration | AC04, AC05, AC09, AC10, AC14 | Covered. |
| 3 Broken integrations noticed | AC04, AC05, AC11, AC17 | Covered. |
| 4 Specification workflow | None | Not covered: Phase 1B. |
| 5 Workflow selection | None | Not covered: Phase 1B. |
| 6 Unsupported completion claims | AC06, AC16 | Covered. Zero tests, skipped tests and evidence for another requirement are rejected in the unit tests only. Evidence is tied to file contents, not to a commit id, so another commit is noticed only if the files differ. |
| 7 Generated agent files | AC07 | Covered. |
| 8 Agent compatibility | AC08, AC09 | Covered. Only Claude Code is tested. |
| 9 Documentation grounding | AC10, AC11 | Covered, for one public library. |
| 10 Session recovery | AC19 | Covered by the owner's report in section 1. |
| 11 Installation safety | AC04, AC05, AC18 | Covered in part. No criterion compares files before and after uninstalling. A manual comparison on 2026-12-27 found leftovers that were not documented. They now are, in the Superpowers README. |
| 12 External data exposure | AC03, AC12 | Covered. Context7 traffic was captured. Superpowers was assessed by reading its code, not by capturing traffic. |
| 13 Licensing and attribution | AC13 | Covered. Only verbatim copies of upstream files are detected. |
| 14 Verification across commits | AC01, AC02, AC15, AC16 | Covered. Commit, merge and clone are tested on fixture repositories. |
| 15 Platforms | None directly | Covered in part. Only the platform in the evidence record has a run; all others are marked unverified. |

The criteria fit the Phase 1A scope, with the gaps above. None was added, removed or reworded. This review does not complete Phase 1, which needs all 15 criteria for all six integrations.
