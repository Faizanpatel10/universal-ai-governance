# Changelog

## Unreleased

- Integrations can be added beside the 21 with data only: a registry of their own, its check in CI, and `scripts/integration_registry.py` to fetch, verify and record them. Nothing registered is run. See [Adding an integration](docs/INTEGRATIONS.md#adding-an-integration).
- `uag.py` says what it checked and what it did not: `status`, `verify --verbose`, `--json`, and components of mixed repositories in `detect`.

## 0.1.0-preview.1: first public preview

**A preview, not a certified or independently verified release.** An independent audit found twelve defects; they are remediated, but the independent retest was blocked, so **none of them is closed**. No branch protection is active. Read [the known limitations](docs/LIMITATIONS.md) before using it.

### What is in it

- Binding rules for coding agents, and generated instruction files for Claude Code, Codex, Cursor, Gemini CLI, OpenCode and Antigravity. Loading is tested for Claude Code only.
- Setting up another project, checking it, upgrading, rolling back and removing the framework again: `scripts/uag.py`.
- A gate for completion claims that runs the evidence again, and traceability from requirement to test.
- [21 pinned upstream tools](docs/INTEGRATIONS.md): specification workflows, documentation lookups, mutation, property-based, browser, container and API testing, static analysis, secret and vulnerability scanning, policies and evaluation of an agent's statements. None is marked `VERIFIED`.
- Workflows for this repository's own CI.

### What it needs

Linux on x86-64, Git and CPython 3.14; the tools are cut off from the network with `unshare` and `ip`. Setting up rules and agent files also works with Python 3.11; the checks do not. Other platforms are unverified. See [Using the framework in your project](docs/GETTING_STARTED.md).

### Known before release

- Independent closure of the audit is outstanding.
- Branch protection (P3B-AC17) is not active.
- The hosted Context7 lookup that the audit named as a condition of release is deferred for this preview. It has not been run.
- One High advisory in `mcp`, a dependency of Semgrep, is excepted until 2027-03-30.
- On Python 3.11, `uag.py fetch` stops with `unrecognized arguments`.
- Where the network cannot be cut off, test, API and browser runs continue and their report says `not isolated`.
- Never tried on a real project.

### Changes since the Phase 5 remediation

Documentation for users and contributors, security policy, license review, the license notices for the template parts in the samples, and the release procedure. The test that refuses undocumented changes now compares with `240b780`. No program, policy, rule, pin or workflow was changed.
