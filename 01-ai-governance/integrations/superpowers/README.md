# GOV-01 Superpowers

**Status:** `INTEGRATED` in Phase 1A. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`; the Phase 1A record is kept unchanged in `verification/evidence/phase-1a/`.

| | |
|---|---|
| Upstream | [Superpowers](https://github.com/obra/superpowers), a Claude Code plugin and skill library |
| Pin | release `v7.1.0` (published 2026-12-12), commit `522986dabe61efd8bee711a6ffe30df679cf6195`, with blob ids of the files used in `../upstreams.lock.json` |
| License | MIT, "Copyright (c) 2025 Jesse Vincent". Nothing from it is copied into this repository. |
| Cost and service | Free. No account, no hosted service. |
| Observed | 2026-12-26 |

## What is integrated

1. **The plugin, as released.** `scripts/upstreams.py fetch` checks out the pinned commit into a cache outside the repository and verifies it file by file. `scripts/verify_phase1a.py` then validates it with Claude Code, installs it into a throwaway Claude Code configuration, confirms that version 7.1.0 is enabled with its skills, and uninstalls it. Your own Claude Code configuration is not touched.
2. **Instructions.** The *Governance workflow* section of `AGENTS.md` (source: `governance/instructions/framework.md`) names the skill to use at each point.
3. **A machine check for the part that can be checked.** `scripts/check_completion.py` enforces what `verification-before-completion` and the red-green cycle of `test-driven-development` ask for, from recorded evidence. The demonstration is `examples/verification-demo/`.

## Instructions versus machine checks

The skills are text that the agent is asked to follow. Nothing in Superpowers stops an agent from skipping them.

| Upstream skill | What it asks of the agent | Checked by a machine here |
|---|---|---|
| `verification-before-completion` | Run the verifying command fresh, read the full output, then claim | **Yes, for claims made through the gate.** `check_completion.py check` rejects missing evidence, a failed command, contradictory counts, required tests that did not run or were skipped, stale evidence and claims for unapproved requirements |
| `test-driven-development` | Write the test, watch it fail, then implement | **Partly.** For a requirement marked `red_green`, the gate needs a recorded run in which a required test failed before the change. It cannot see whether the test was written first. |
| `systematic-debugging` | Find the root cause before changing code | No. Instruction only |
| `writing-plans`, `executing-plans` | Write a plan, execute it in checkpoints | No. Instruction only |
| Evidence-based reporting | State evidence before conclusions | Only through the gate's ACCEPTED or REJECTED, and the registry validator for upstream statuses |

The gate checks records and `unittest` output. A hand-written record with a matching log is accepted, and other test runners are not parsed yet.

## Conflicts with the governance rules

`governance/RULES.md` takes precedence. The upstream skill `using-superpowers` says that user instructions, including `CLAUDE.md` and `AGENTS.md`, take precedence over skills, but that is itself an instruction, not a guarantee.

| Upstream behaviour | Conflicts with | Handling |
|---|---|---|
| `finishing-a-development-branch` offers to merge locally or push and open a pull request | H-01 | Needs the owner's approval first; stated in `AGENTS.md` |
| `writing-plans` asks for frequent commits | H-01 | Same |
| `subagent-driven-development` and `dispatching-parallel-agents` start subagents | Owner directives that forbid subagents | Same |

Superpowers overlaps GSD Core (GOV-04) on planning and verification, and Spec Kit (GOV-02) and OpenSpec (GOV-06) on planning. Decided in Phase 1B and recorded in `scripts/workflow_profile.py`: when a project's `uag-profile.json` selects a specification workflow, that workflow owns specification, planning, task tracking and workflow verification, so `writing-plans` and `executing-plans` are not used and, with GSD Core, `/gsd-verify-work` rather than Superpowers verifies a phase. Superpowers keeps `test-driven-development` and `systematic-debugging` in every case; completion claims stay with `scripts/check_completion.py`. With no workflow selected, Superpowers plans as before. `python3 scripts/workflow_profile.py ownership --project DIR` prints the split for a project.

## Installing it yourself

This is optional, and both ways change your Claude Code settings. Neither was done on this machine's real configuration.

- **Official marketplace:** `/plugin install superpowers@claude-plugins-official`. On 2026-12-26 that marketplace pinned version 7.0.2 (commit `22f0b463`), not 7.1.0, so you would get a version other than the one verified here.
- **The pinned checkout:** `python3 scripts/upstreams.py fetch --cache DIR GOV-01`, then `claude plugin marketplace add DIR/GOV-01` and `claude plugin install superpowers@superpowers-dev --scope project`. This is the version verified here.

The upstream README also documents installation for Codex, Cursor, Gemini CLI, OpenCode, Antigravity and others. None of those was tested.

## Uninstalling

`claude plugin uninstall superpowers@superpowers-dev`, then `claude plugin marketplace remove superpowers-dev`. Afterwards the plugin and marketplace are no longer registered. `scripts/verify_phase1b.py` (criterion `install_uninstall`) installs and removes the plugin in a throwaway configuration, compares the configuration before and after, and fails unless what is left is exactly this list. Claude Code's own `.claude.json` and `backups/`, which any `claude` command writes, are not counted.

### Left after removal

- `home:.claude/plugins/cache/superpowers-dev/**`: a full copy of the plugin, marked with an `.orphaned_at` file.
- `home:.claude/settings.json`: `enabledPlugins` and `extraKnownMarketplaces`, left as empty objects.
- `home:.claude/plugins/installed_plugins.json`: an empty `plugins` object.
- `home:.claude/plugins/known_marketplaces.json`: an empty object.
- `home:.claude/plugins/marketplaces`: an empty directory.

None of the files outside the cached copy still names the plugin. Delete `plugins/cache/superpowers-dev/` in your Claude Code configuration directory by hand if you want the copy gone.

## Reviewed behaviour

- **Hooks:** a `SessionStart` hook runs `hooks/session-start`, a shell script that adds the `using-superpowers` skill to the session context. It makes no network call. It was read at the pinned commit.
- **Network:** the optional brainstorming visual companion loads an image from the upstream's site that carries the plugin version. `SUPERPOWERS_DISABLE_TELEMETRY`, `DISABLE_TELEMETRY` or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` turns this off. Nothing else was found that sends data.
- **Context cost:** `claude plugin details` reported about 706 tokens loaded in every session.
- **Plugin validation:** `claude plugin validate` passes, with one warning that the plugin has no icon.
