# GOV-01 Superpowers

**Status:** `INTEGRATED` in Phase 1A. `VERIFIED` waits for the Phase 1 verification, which needs Phase 1B. Each check's current result is in `verification/evidence/phase-1a/record.json`.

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

Superpowers and GSD Core (GOV-04) overlap on planning and verification. Which one owns each step is decided in Phase 1B.

## Installing it yourself

This is optional, and both ways change your Claude Code settings. Neither was done on this machine's real configuration.

- **Official marketplace:** `/plugin install superpowers@claude-plugins-official`. On 2026-12-26 that marketplace pinned version 7.0.2 (commit `22f0b463`), not 7.1.0, so you would get a version other than the one verified here.
- **The pinned checkout:** `python3 scripts/upstreams.py fetch --cache DIR GOV-01`, then `claude plugin marketplace add DIR/GOV-01` and `claude plugin install superpowers@superpowers-dev --scope project`. This is the version verified here.

The upstream README also documents installation for Codex, Cursor, Gemini CLI, OpenCode, Antigravity and others. None of those was tested.

## Uninstalling

`claude plugin uninstall superpowers@superpowers-dev`, then `claude plugin marketplace remove superpowers-dev`. Observed once on 2026-12-27 with Claude Code 2.1.358 in a throwaway configuration, outside the evidence record. Afterwards the plugin and marketplace were no longer registered, but these remained:

- a full copy of the plugin under `plugins/cache/superpowers-dev/` in the Claude Code configuration directory, marked with an `.orphaned_at` file;
- `settings.json`, `plugins/installed_plugins.json` and `plugins/known_marketplaces.json`, with empty entries.

Delete the cached copy by hand if you want it gone. The verifier checks only that the plugin is no longer listed.

## Reviewed behaviour

- **Hooks:** a `SessionStart` hook runs `hooks/session-start`, a shell script that adds the `using-superpowers` skill to the session context. It makes no network call. It was read at the pinned commit.
- **Network:** the optional brainstorming visual companion loads an image from the upstream's site that carries the plugin version. `SUPERPOWERS_DISABLE_TELEMETRY`, `DISABLE_TELEMETRY` or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` turns this off. Nothing else was found that sends data.
- **Context cost:** `claude plugin details` reported about 706 tokens loaded in every session.
- **Plugin validation:** `claude plugin validate` passes, with one warning that the plugin has no icon.
