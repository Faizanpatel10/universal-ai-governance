# universal-ai-governance
Universal AI development, verification, governance and quality assurance framework.

Rules for coding agents, and checks that do not take the agent's word for it: a completion claim is accepted only after the tests behind it have been run again.

> **Public preview (0.1.0-preview.1). Not certified, and not independently verified.** An independent audit found twelve defects; they are remediated, but the independent retest was blocked, so none of them is closed. No branch protection is active. It has been tried on small samples only, on Linux x86-64. Read [the known limitations](docs/LIMITATIONS.md) first. No framework can guarantee zero hallucinations or perfect software.

## What you get

- **Rules and agent files.** One set of binding rules, generated into the file each coding agent reads.
- **A gate for "done".** Each requirement names its tests and checks. A claim is accepted only if they pass now, not because a log says so.
- **Optional checks:** your tests and mutation testing, static analysis, secret detection, policies, vulnerable dependencies, browser, container and API tests, and specification workflows.
- **21 upstream tools**, each pinned to an exact version and run from a cache, never copied into your project: [integration matrix](docs/INTEGRATIONS.md).
- **Easy to take out.** Installing shows a plan first, never replaces your files, and can be upgraded, rolled back and removed.

## Requirements and supported platforms

**Supported: Linux on x86-64 with CPython 3.14.** macOS, Windows, ARM and other architectures are unverified.

| Needed | For |
|---|---|
| CPython 3.14 and Git | everything. With Python 3.11 only the rules and agent files set up |
| util-linux `unshare`, iproute2's `ip`, and user namespaces open to ordinary programs | cutting the optional checks off from the network |
| Node.js 24, the .NET SDK, Docker | only the checks that use them |

**Without network isolation,** `enforcement`, `supply-chain` and AI evaluation are `BLOCKED`, but **tests, API and browser runs go on with the network open,** and only their reports say so. Ubuntu 24.04 and Docker's default settings do not allow the isolation. [Details](docs/GETTING_STARTED.md#requirements-and-supported-platforms).

## Quick start

Your project must be a Git repository.

```sh
git clone https://github.com/Faizanpatel10/universal-ai-governance ~/universal-ai-governance
cd path/to/your-project
python3 -I -S ~/universal-ai-governance/scripts/uag.py detect                       # what fits this project
python3 -I -S ~/universal-ai-governance/scripts/uag.py install --checks enforcement          # shows the plan only
python3 -I -S ~/universal-ai-governance/scripts/uag.py install --checks enforcement --write  # does it
python3 -I -S governance/uag.py fetch                                               # downloads only what you chose
python3 -I -S governance/uag.py verify                                              # runs the checks
```

Use a full clone, and keep it: your project uses the framework from there. Releases are tags; check one out to stay on it. Always start the programs with `python3 -I -S`, [for this reason](docs/GETTING_STARTED.md#start-it-with--i--s).

Without `--checks` you get rules and agent files only, and nothing is downloaded. To remove it again: `python3 -I -S governance/uag.py uninstall --write`.

## Supported agents

| Agent | Reads | Status |
|---|---|---|
| Claude Code | `CLAUDE.md` | loading **tested** (2.1.358) |
| OpenAI Codex, Cursor | `AGENTS.md` | documented by the vendor, not tested |
| Gemini CLI | `GEMINI.md` | documented by the vendor, not tested |
| OpenCode | `AGENTS.md`, `opencode.json` | documented by the vendor, not tested |
| Antigravity | `AGENTS.md`, `.agents/rules/` | documented by the vendor, not tested |
| Browser-based chats | nothing | unsupported |

That an agent loads the rules does not mean that it follows them. Details and sources: [agent compatibility](01-ai-governance/integrations/agents-md/README.md#agent-compatibility).

## Documentation

| To | Read |
|---|---|
| install, upgrade, roll back and remove | [Using the framework in your project](docs/GETTING_STARTED.md) |
| see it work, from a requirement to an accepted claim | [Examples](docs/EXAMPLES.md) |
| configure the checks | [Configuration](docs/CONFIGURATION.md) |
| know what each of the 21 tools does, or add one | [Integrations](docs/INTEGRATIONS.md) |
| know what it does **not** do | [Known limitations](docs/LIMITATIONS.md) |
| understand the design | [Architecture](docs/ARCHITECTURE.md), [roadmap](docs/ROADMAP.md), [project state](docs/PROJECT_STATE.md) |
| contribute or report a problem | [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) |
| see what changed | [CHANGELOG.md](CHANGELOG.md) |

## Layout

| Path | Contents |
|---|---|
| [`01-ai-governance/`](01-ai-governance/README.md) | 6 upstreams: specification, context, documentation grounding |
| [`02-testing-and-validation/`](02-testing-and-validation/README.md) | 7 upstreams: mutation, property, browser, integration and API testing |
| [`03-independent-enforcement/`](03-independent-enforcement/README.md) | 8 upstreams: hooks, CI, policy, scanning, evaluation |
| [`governance/`](governance/RULES.md) | the binding rules and the registry of the upstreams |
| [`scripts/`](docs/ARCHITECTURE.md) | the programs |
| [`verification/`](verification/README.md) | acceptance criteria and evidence |
| [`examples/`](docs/EXAMPLES.md#sample-projects) | small sample projects |
| [`.github/workflows/`](03-independent-enforcement/ci/README.md) | the workflows of this repository's CI, and how they decide |

## Checking this repository

These commands check the framework itself, not your project. They need a full clone.

```sh
python3 -I -S scripts/validate_inventory.py
python3 -I -S scripts/integration_registry.py check
python3 -m unittest discover -s tests
python3 -I -S scripts/fault_inject.py
```

The evidence of each phase describes the merge of that phase and is reported stale on later commits. How to check it, and what it does not prove: [verification](verification/README.md).

## License

Original code is MIT licensed; see [LICENSE](LICENSE). The upstream projects keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
