# GOV-04 GSD Core

**Status:** `INTEGRATED` in Phase 1B. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`.

| | |
|---|---|
| Upstream | [GSD Core](https://github.com/open-gsd/gsd-core), the maintained successor of the archived `gsd-build/get-shit-done` |
| Pin | release `v1.26.0` (2026-12-26), commit `c155d2a20a4fab25fece28eb36655259b918cd8d`; npm `@opengsd/gsd-core` 1.26.0, whose `gitHead` is that commit (integrity and file hashes in `../upstreams.lock.json`) |
| License | MIT, "Copyright (c) 2026 Open GSD". Nothing from it is copied into this repository. |
| Cost and service | Free. No account and no hosted service. Workflows use your coding agent's model. |
| Runtime | Upstream requires Node.js 24 or later and npm 10 or later. Tested here only on Linux x86-64 with Node 24; any other platform is unverified. 120 packages locked in `runtime/package-lock.json`, none with an install script; optional platform packages left out |
| Observed | 2026-12-27 |

## What is integrated

1. **The package, as released.** `scripts/upstreams.py fetch` installs the lock into the cache with install scripts disabled and `--omit=optional`; `upstreams.py verify` checks the integrity and file hashes.
2. **The workflow, run once from start to finish** on `examples/gsd-core-demo/`: new project (PROJECT, REQUIREMENTS, ROADMAP, STATE, config), plan phase 1, execute test-first, summary, verification, phase complete; then plan phase 2, start it, **pause** (`HANDOFF.json`, `.continue-here.md`, `state record-session`), **resume** in a new process from the saved files, finish and verify. The prompt roles were carried out inline by the implementing agent because the owner's directive forbids subagents; every state change went through `gsd-tools`.
3. **Recovery fixture.** `examples/gsd-core-demo/recovery/paused/` is the project exactly as it was when the session paused.
4. **Verification.** `scripts/verify_phase1b.py`:
   - `gsd_core_workflow` installs GSD Core locally into a copy of the sample and requires `validate health` to report healthy, both phases complete with passed verification, the plan, summary, artifact and key-link gates to pass, and `milestone complete` to archive. A missing summary and code changed after verification must be reported as gaps.
   - `gsd_core_recovery` starts from a copy of the paused state only and requires `gsd-tools` to report phase 2, where the session stopped, the resume file, the remaining task and the missing summary and verification. It then replays the continuation onto it and requires the phase and milestone to complete.

## Instructions versus machine checks

| GSD step | What it is | Checked by a machine here |
|---|---|---|
| `/gsd-new-project`, `/gsd-plan-phase`, `/gsd-execute-phase`, `/gsd-verify-work`, `/gsd-pause-work`, `/gsd-resume-work` | Prompt workflows that call `gsd-tools` | Their results, by the `gsd-tools` gates |
| `verify phase-completeness`, `verification status`, `verify plan-structure`, `verify-summary`, `verify artifacts`, `verify key-links`, `validate health` | Deterministic `gsd-tools` commands | Yes |
| Requirement to plan traceability (`requirements:` in PLAN frontmatter) | Enforced by the upstream plan checker prompt | Yes, by `spec_trace.py`, which also needs a test and accepted evidence |

## Installing it yourself

Upstream runs `npx @opengsd/gsd-core@latest`, which is unpinned and may install globally. The way used here is pinned and local to one project:

```sh
python3 scripts/upstreams.py fetch --cache DIR GOV-04
cd your-project && node DIR/GOV-04/node_modules/@opengsd/gsd-core/bin/install.js --claude --local
```

The local install writes about 900 files into the project's `.claude/` (skills, agents, the `gsd-core` runtime and hooks) and adds hooks to `.claude/settings.json`. With `HOME` and `CLAUDE_CONFIG_DIR` pointing at a throwaway directory, nothing was written there. Planning files are committed by default (`planning.commit_docs`, `git.create_tag`); commits need the owner's approval under rule H-01, so the sample sets both to false.

## Uninstalling

`node .../bin/install.js --claude --local --uninstall`. Upstream's architecture document says this removes all GSD files, hooks and settings; it leaves the items below. `scripts/verify_phase1b.py` (criterion `install_uninstall`) installs and uninstalls in a throwaway project and home and fails unless what is left is exactly this list. The home directory is not changed.

### Left after removal

- `project:.claude/settings.local.json`: `{"worktree": {"baseRef": "head"}}`, which the installer sets for Claude Code worktrees.
- `project:.claude/agents`: an empty directory.
- `project:.claude/commands`: an empty directory.

To finish the removal, delete those three, and `.claude/` if it is then empty.

## Network and data

Observed with the planted-marker capture in `verify_phase1b.py` (criterion `offline_exposure`):

- `gsd-tools` and the installer made no network call.
- The `SessionStart` hook starts a background worker that runs `npm view @opengsd/gsd-core version`, which asks the npm registry for the latest version. It sends the package name, not project content.
- That `npm view` is a `GET https://registry.npmjs.org/@opengsd%2fgsd-core`. npm itself may also ask `registry.npmjs.org` for its own latest version (npm's update notifier, at most once a day).
- UAG's configuration sets npm's own switch `npm_config_update_notifier=false`, which removes npm's notifier call. **The GSD Core update check itself stays**: version 1.26.0 has no option to turn it off (`hooks/gsd-check-update.js`), and the installer always registers it. It runs at the start of every agent session in a project with GSD Core installed.
- The optional MCP server uses `@anthropic-ai/claude-agent-sdk` (code read, not exercised).

The planted marker was never sent.

**Enforcement boundary.** UAG's configuration applies where UAG runs the tool: in `scripts/verify_phase1b.py`, and where an agent follows the UAG instructions. Running the upstream tool directly, or from another environment, is outside that boundary, and nothing in UAG stops it.

## Dependencies and licensing

`@anthropic-ai/claude-agent-sdk` (0.2.141 in the lock) is a required runtime dependency, so npm always fetches it with GSD Core; `--omit=optional` does not apply. Its license field is "SEE LICENSE IN README.md", and its `LICENSE.md` reads "© Anthropic PBC. All rights reserved. Use is subject to the Legal Agreements" on Anthropic's legal page; its README names the Commercial Terms of Service and the Privacy Policy and says that use of the SDK collects usage and feedback data. It is not open source. In GSD Core 1.26.0 only the optional MCP server (`gsd-core/bin/lib/mcp-server.cjs`) loads it (code search), and UAG does not use that server. UAG fetches it into the cache only, never copies it into this repository, and lists only its name, version and hash in the lock file. Whoever installs GSD Core accepts those terms for it.

The other 101 packages installed with GSD Core declare MIT, ISC, BSD-2-Clause or BSD-3-Clause (package metadata, 2026-12-27).

## Conflicts and overlap

GSD Core, Spec Kit (GOV-02) and OpenSpec (GOV-06) are alternatives; `uag-profile.json` selects at most one. GSD Core overlaps Superpowers on planning and verification. With GSD Core selected:

| Step | Owner |
|---|---|
| Specification, planning, task tracking, implementation | GSD Core |
| Phase verification | GSD Core `/gsd-verify-work` (`VERIFICATION.md`), not Superpowers |
| Session state and recovery | GSD Core `STATE.md`, `/gsd-pause-work`, `/gsd-resume-work` |
| Test-first development, debugging | Superpowers `test-driven-development`, `systematic-debugging` |
| Completion claims, traceability | UAG `check_completion.py`, `spec_trace.py` |

## Limits

- Only the Claude Code local install and Linux x86-64 with Node 24 were tested.
- The workflow prompts ran once, inline, without GSD's subagents. The recovery check replays the continuation that the implementing agent wrote; it does not show that a new agent session would write it.
