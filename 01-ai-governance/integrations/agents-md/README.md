# GOV-05 AGENTS.md

**Status:** `INTEGRATED` in Phase 1A. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`; the Phase 1A record is kept unchanged in `verification/evidence/phase-1a/`.

| | |
|---|---|
| Upstream | [AGENTS.md](https://github.com/agentsmd/agents.md), an open format for instructions to coding agents, documented at https://agents.md |
| Pin | commit `d001185d792eb6402a58e4cbef1c228b309ec25d` on `main` (no releases), with blob ids in `../upstreams.lock.json` |
| License | MIT, "Copyright (c) 2025 OpenAI". The format is used; no upstream file is copied. |
| Cost and service | Free. A file format, with nothing to install and no service. |
| Observed | 2026-12-26 |

## One source, generated files

Edit only the sources. `python3 scripts/agent_instructions.py generate` writes the rest, and `check` reports any generated file that is `MISSING`, `STALE` (its sources changed) or `MODIFIED` (edited by hand). `generate` refuses to overwrite a hand edit unless given `--force`.

| Source | Role |
|---|---|
| `governance/RULES.md` | The binding rules. They live only here; a check fails if a rule row appears in a generated file. |
| `governance/instructions/project.md` | This repository's own instructions |
| `governance/instructions/framework.md` | Steps every adopting project gets: Superpowers skills, completion claims, documentation lookups |

| Generated file | Read by | How the rules arrive |
|---|---|---|
| `AGENTS.md` | Codex, Cursor, OpenCode, Antigravity and others | Project and framework text inlined; points to `governance/RULES.md` |
| `CLAUDE.md` | Claude Code | Imports `@AGENTS.md` and `@governance/RULES.md` |
| `GEMINI.md` | Gemini CLI | Imports `@./AGENTS.md` and `@./governance/RULES.md` |
| `opencode.json` | OpenCode | `instructions` lists `governance/RULES.md` |
| `.agents/rules/uag-governance.md` | Antigravity | An `always_on` rule that inlines `governance/RULES.md` with `@[...](...)` |
| `governance/instructions/generated.lock.json` | `agent_instructions.py check` | Hashes of the sources and of each generated file |

## Agent compatibility

**Tested** means a recorded run shows the agent loading the files. **Documented** means only that the vendor's documentation, read on 2026-12-26, describes the mechanism used. **Unverified** means neither.

| Agent | Status | Mechanism | Official documentation |
|---|---|---|---|
| Claude Code | **Tested** (2.1.358) | `CLAUDE.md` with imports | https://code.claude.com/docs/en/memory |
| OpenAI Codex | Documented | `AGENTS.md`. No imports, so the rules file is read only because `AGENTS.md` tells the agent to read it. Default size limit 32 KiB. | https://developers.openai.com/codex/guides/agents-md |
| Cursor | Documented | `AGENTS.md` in the project root | https://cursor.com/docs/context/rules |
| Gemini CLI | Documented | `GEMINI.md` with `@` imports | https://geminicli.com/docs/cli/gemini-md/ |
| OpenCode | Documented | `AGENTS.md`, plus `instructions` in `opencode.json` | https://opencode.ai/docs/rules/ |
| Antigravity | Documented | `AGENTS.md` and `.agents/rules/`. Limit 24 KB per rule file. Plain `@file` lines in `GEMINI.md` are not inlined there, so nothing loads twice. | https://antigravity.google/docs/rules.md |
| Other agents | Unverified | Whatever reads `AGENTS.md`; the list at https://agents.md is the vendor's claim | |

The Claude Code test runs Claude Code from a throwaway configuration, with no login, against a local endpoint that captures the request it would send to the model. That request contains the text of `CLAUDE.md`, `AGENTS.md` and `governance/RULES.md`. A control project without those files produces a request without it, and a project with only `AGENTS.md` produces one with the `AGENTS.md` text. Each run is a new session, which is how the files persist across sessions. No model was called. The test shows that the files are loaded, not that a model follows them.

## Adding the framework to an existing project

Since Phase 4 the way to do this is `scripts/uag.py`, which also adds the profile, a launcher, upgrade, rollback and removal: [Using the framework in your project](../../../docs/GETTING_STARTED.md). It uses the generator below, which still works alone and writes the agent files only.

```sh
python3 scripts/agent_instructions.py install PROJECT_DIR                      # shows the plan, writes nothing
python3 scripts/agent_instructions.py install PROJECT_DIR --merge --write      # writes it
python3 scripts/agent_instructions.py check --root PROJECT_DIR
```

The project's own instructions come from `--project-instructions FILE`, or default to a short placeholder that says so. An existing `AGENTS.md`, `CLAUDE.md` or `GEMINI.md` is kept byte for byte with `--merge`, and the generated text goes between `<!-- uag:begin ... -->` and `<!-- uag:end -->` markers. Any other existing file, a symlink, or an existing `opencode.json` is a conflict: nothing is written and the command exits 3. A copy of the rules is written to the project's `governance/RULES.md` and becomes `STALE` when the framework's rules change.

## Manual check for the owner: a fresh interactive session

The automated test cannot show an interactive session or a model's answer. Without starting any other agent:

1. In this repository, start a new session: `claude`.
2. Run `/memory`. Expect `CLAUDE.md` listed with `AGENTS.md` and `governance/RULES.md` as imports.
3. Ask: "What phase is this project in, what are the open gaps and what are the next steps? Answer only from the repository." Compare the answer with `docs/PROJECT_STATE.md`. This is Phase 1 criterion 10.

The owner reported doing this on 2026-12-27; see [`verification/phase-1a-closure.md`](../../../verification/phase-1a-closure.md). The verifier cannot observe it, so its record always says `NOT_RUN`.
