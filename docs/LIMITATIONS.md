# Known limitations

Read this before you rely on anything here. This is a **public preview**. It is not certified, and it has had no completed independent security review. No set of rules or tools guarantees the absence of hallucinations, defects or vulnerabilities.

## Review status

- **An independent audit found twelve defects** (five High, six Medium, one Low) in the state of 2026-12-31, by another AI. The implementing agent remediated them: [report](../verification/phase-5-remediation.md).
- **Independent closure is outstanding.** The independent retest was blocked, so no verdict exists. **None of the twelve findings is closed**, and the remediation has had no independent review.
- The code, the checks that judge it, the acceptance criteria and the samples were written by the same AI agent. No line-by-line human review is recorded.
- The tests added by the remediation and the changes to earlier tests have no recorded review.

## Nothing is enforced independently

- **No branch protection is active** on this repository (criterion P3B-AC17, `NOT_RUN`, deferred by the owner). A failed check blocks no merge.
- Everything `uag.py` runs, runs where the agent runs. Whoever can write to a project can change its profile, skip the checks, or pass the commit hook with `--no-verify`.
- Evidence is ordinary files. Someone with write access can forge a consistent set. `check_completion.py check` therefore runs the checks again; `--recorded` does not and never accepts.
- The tests belong to the checked project and run in the runner's own process. Code written to deceive can report results of tests that did nothing. A passing check shows that those tests pass, not that they are good.
- `uag-profile.json`, `requirements.json` and an approver's name are files the author can edit. Only a protected review would stop that.
- The rules and skills are instructions. No test shows that any agent follows them.

## Starting the programs

Start the framework with `python3 -I -S`. Without those options, files of a checked project or folders in `PYTHONPATH` can answer in its place. Even with them, `PYTHONEXECUTABLE` or `__PYVENV_LAUNCHER__` can name a program with a made-up library that runs first and can print anything. See [Start it with `-I -S`](GETTING_STARTED.md#start-it-with--i--s).

## Platforms and versions

| Platform | Status |
|---|---|
| **Linux x86-64 with CPython 3.14** | **the supported platform of this preview** |
| Kali Linux, CPython 3.14, Node.js 24: the development computer | recorded runs |
| GitHub's Ubuntu 24.04 runners, CPython 3.14, namespaces opened | this repository's CI for earlier pull requests; it has not run this preview's changes |
| A Debian-based `python:3.14` container, namespaces opened, iproute2 added | setting up, Python tests, enforcement and removal of a new project, 2027-01-01 |
| Other Linux distributions | not tried |
| Python 3.11 | setting up, checking and removing rules and agent files worked in a clean container on 2027-01-01; the optional checks do not work, see below |
| Python 3.12 and 3.13 | not tested; not covered by any evidence record |
| macOS, Windows, ARM, other Linux architectures | **unverified** |
| Systems without `/proc`, unprivileged user namespaces (`unshare -rn`) or iproute2's `ip` | checks that need them are `BLOCKED`; test runs continue with the network open |

The Python lock files of several tools were resolved for CPython 3.14 on Linux x86-64 only. **On Python 3.11 those tools did not install** (2027-01-01), among them Semgrep, which `enforcement` needs, and Hypothesis. Other versions were not tried.

**Known defect on Python 3.11:** `uag.py fetch` stops with `upstreams.py: error: unrecognized arguments` before downloading anything, because that version's argument parser rejects names that follow `--cache DIR`. Verification then reports `BLOCKED`, never `PASS`. Use CPython 3.14.

In a Docker container with default settings, `unshare -rn` was refused and `enforcement` was `BLOCKED`. The official `python` images have no `ip`, which is needed too, although the message names `unshare` only. Where the tools cannot be cut off from the network, **`testing` runs anyway, and its report says `not isolated`.**

## Agents

Only Claude Code's loading of the generated files is tested, with version 2.1.358. Codex, Cursor, Gemini CLI, OpenCode and Antigravity are supported from their documentation only, as read on 2026-12-26. Browser-based chats get nothing from a repository.

## Scope of the checks

- **Never tried on a real project.** All runs use small samples. Monorepos and several setups in one repository are not supported.
- **Test runners:** pytest, Mocha and `dotnet test` only, offline, with dependencies already on disk. StrykerJS works with Mocha only and does not check types; .NET with one test project and vstest.
- **Running applications:** one headless Chromium build (no Firefox, WebKit, Chrome or Edge), PostgreSQL only, one OpenAPI 3.0 JSON file. GraphQL, YAML descriptions and authentication were not tried. Container runs are not isolated from the network.
- **Static analysis** covers a small set of patterns in Python, JavaScript, TypeScript and C#. No finding is no proof of no vulnerability.
- **Secret scanning** is not comprehensive. Files that Git ignores are not scanned.
- **CI for your project** is not provided. The workflows expect the framework in the same repository; the reusable workflow was never tried elsewhere.
- **Container and browser tests are not part of CI.** For two samples CI reports them `LOCAL_ONLY`, `NOT_RUN`. `ci.py runtime` runs them before a release; nothing enforces that step.
- `spec_trace.py` checks that links between requirement, task, test and evidence exist, not that a test covers its requirement.
- `rollback` goes back one step, in one clone.
- **Added integrations are registered, pinned and verified, not run.** The framework has no adapter for them, and whether an assessment is right is not checked. The `uag` command does not list them. .NET packages, container images, browsers and `.zip` archives cannot be added without changing `scripts/upstreams.py`.

## Not yet run, or not verified

- A hosted Context7 lookup on the remediated files, which the auditor made a condition for release. **The owner deferred it for this preview** (2027-01-01); it has not been run, so the condition is not met. Context7 stays off by default.
- Any run on a platform other than the one above.
- An owner's approving review that opens the gate at GitHub.

## Dependencies

- **One known High advisory is excepted, not fixed:** `mcp` 1.29.0 in Semgrep, until 2027-03-30. After that date the `dependencies` check of this repository fails until it is resolved. [EXCEPTIONS.md](../03-independent-enforcement/integrations/EXCEPTIONS.md).
- The dependency check of this repository fails on High and Critical findings only. It passes with Medium findings, which its report lists; they are not fixed.
- The pinned Conftest is vulnerable to GO-2026-7038 (a denial of service). The adapter refuses the input that triggers it; that is a mitigation, not a fix.
- Further advisories of tool dependencies, and what is unassessed: [ADVISORIES.md](../03-independent-enforcement/integrations/ADVISORIES.md). Advisories appear daily; the reviews are dated.
- Dependency licenses were read from each package's declaration, not from every license text: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).
- GSD Core depends on a proprietary Anthropic package, and runs an update check against the npm registry that cannot be switched off. OpenSpec sends telemetry unless it is run as described.
- Trivy's database goes out of date after 72 hours, and the check is then `BLOCKED` until it is fetched again.
