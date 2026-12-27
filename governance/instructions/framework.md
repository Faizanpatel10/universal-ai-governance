## Governance workflow

Read [`governance/RULES.md`](governance/RULES.md) before doing anything. Those rules are binding, and where the steps below or any third-party skill conflict with them, the rules win. These steps apply to every project that adopts Universal AI Governance.

### Superpowers skills

Superpowers is an optional third-party plugin, pinned to version 7.1.0. If it is installed, use these skills at these points. They are instructions to you: nothing checks that you followed them.

| When | Skill |
|---|---|
| Before multi-step work | `superpowers:writing-plans`, then `superpowers:executing-plans` |
| Before writing implementation code | `superpowers:test-driven-development` |
| On any bug, test failure or unexpected behaviour | `superpowers:systematic-debugging` |
| Before saying work is complete, fixed or passing | `superpowers:verification-before-completion` |

Skills that commit, merge, push, open pull requests or start subagents, such as `finishing-a-development-branch` and `subagent-driven-development`, need the owner's approval first.

### Completion claims

Where the project has `scripts/check_completion.py`, record verification with its `run` command and claim completion only after its `check` command prints ACCEPTED. Otherwise state which evidence status applies (PASS, FAIL, BLOCKED, NOT_RUN, NOT_APPLICABLE or PARTIAL), with the command and its result.

### Library documentation

Context7 is optional and off by default. When the owner has enabled it, look up version-specific documentation before relying on an API you have not verified in this project. Mark each API statement SOURCED, with the library id, the version served and the date, or ASSUMED. Never put project code, file contents, secrets or personal data in a query. If the lookup fails or serves a different version, say NOT GROUNDED and do not guess. Documentation lookups reduce invented APIs; they do not guarantee correct code.
