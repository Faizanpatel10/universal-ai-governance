# GOV-06 OpenSpec

**Status:** `INTEGRATED` in Phase 1B. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`. That record describes 2.4.2; the checks repeated for 2.5.0 are in `verification/evidence/remediation-2026-12-30/record.json`.

| | |
|---|---|
| Upstream | [OpenSpec](https://github.com/Fission-AI/OpenSpec), change proposals and spec deltas for existing projects |
| Pin | release `v2.5.0` (2026-12-29), commit `7c853de78c51fc31a2728296f38eae754b9798d5`; npm `@fission-ai/openspec` 2.5.0 (integrity and file hashes in `../upstreams.lock.json`) |
| License | MIT, "Copyright (c) 2025 FISSION AI INC". Nothing from it is copied into this repository. |
| Cost and service | Free CLI. No account needed. Telemetry to a hosted service is **on by default upstream**; UAG turns it off per run (see *Network and data*). |
| Runtime | Upstream requires Node.js 22.20 or later. Tested here only on Linux x86-64 with Node 24; any other platform or version is unverified. 60 packages locked in `runtime/package-lock.json`, none with an install script |
| Observed | 2026-12-27 with 2.4.2; the checks that OpenSpec affects were repeated on 2026-12-30 with 2.5.0 |

## What is integrated

1. **The package, as released**, installed from the lock into the cache with install scripts disabled and verified by `scripts/upstreams.py verify`.
2. **An actual change to an existing project.** `examples/openspec-demo/` started as a working greeting module with one test (kept in `baseline/`). The change `handle-blank-names` has a proposal, spec deltas with scenarios, a design and tasks; the new tests failed on the existing code, then the code was changed and the tasks done. The prompt steps were carried out by the implementing agent; every check is the upstream CLI.
3. **Verification.** `scripts/verify_phase1b.py` (criterion `openspec_workflow`) runs `openspec init` on a copy (the existing `openspec/` is left unchanged), `validate --strict`, `status`, `instructions apply` and `archive`. It shows that the change's tests fail on the baseline code while its existing test passes, and that archive merges the requirements into `openspec/specs/greeting/spec.md`. It also shows that an open task makes the non-interactive archive refuse (`archive_tasks_incomplete`), that a requirement without a scenario fails validation, and that `spec_trace.py` rejects an untraced requirement, an open task and a missing claim.

## Instructions versus machine checks

| OpenSpec step | What it is | Checked by a machine here |
|---|---|---|
| propose, apply, archive skills | Prompts for the coding agent | Their results, by the CLI below |
| `openspec validate --strict` | CLI | Yes: deltas, requirement wording and scenarios |
| `openspec archive --json` | CLI | Yes: refuses open tasks. `archive --yes` only warns and archives anyway |
| Requirement to test traceability | Not part of OpenSpec | Yes, by `spec_trace.py`; each task names its requirement |

Upstream notes that the CLI's deterministic spec merge is in maintenance mode and recommends the archive skill when working with an agent; the verifier uses the CLI because it is deterministic.

## Installing it yourself

Every upstream installation method is global. The way used here runs the pinned package from the cache:

```sh
python3 scripts/upstreams.py fetch --cache DIR GOV-06
cd your-project && OPENSPEC_TELEMETRY=0 node DIR/GOV-06/node_modules/@fission-ai/openspec/bin/openspec.js init --tools claude --scope project
```

Always pass `--scope project`. Without it, `init --tools claude` installs its skills globally in `~/.agents/skills` for every project on the machine. With it, the skill files go into the project's `.agents/skills/` and `.claude/skills/openspec*` are links to them. `init` also always writes `~/.local/share/openspec/projects.json` with the project's absolute path; that file stays on your machine.

## Uninstalling

There is no uninstall command. Upstream's guide (`docs/installation.md`) says to delete `openspec/` and the `openspec-*` skills of each tool. `scripts/verify_phase1b.py` (criterion `install_uninstall`) follows those steps in a throwaway project and home and fails unless what is left is exactly this list.

### Left after removal

- `project:.claude/skills/openspec`: a link whose name lacks the dash in `openspec-*`.
- `project:.agents/**`: the skill files the links pointed to, and `.agents/skills/.openspec-target`.
- `home:.local/share/openspec/projects.json`: the list of initialized projects, not mentioned in the upstream guide.

To remove OpenSpec completely, also delete `.claude/skills/openspec`, `.agents/skills/openspec*` and `.agents/skills/.openspec-target` (then the empty `.agents/` and `.claude/skills/`), and remove the project's entry from `~/.local/share/openspec/projects.json`. The verifier shows that this returns the project to its earlier state. Keep `openspec/specs/` and `openspec/changes/archive/` if you want the history.

## Network and data

Observed with the planted-marker capture in `verify_phase1b.py` (criterion `offline_exposure`), which records and blocks every outbound call:

| Configuration | Sent | To | Credentials |
|---|---|---|---|
| Upstream default | after the first-run notice, one event per command: command name, version, an anonymous id, surface `cli`; IP tracking disabled | `edge.openspec.dev` (PostHog) | PostHog's public project key |
| UAG (`OPENSPEC_TELEMETRY=0`, `DO_NOT_TRACK=1`, `OPENSPEC_NO_UPDATE_CHECK=1`) | nothing | | |

`openspec update` also asks the npm registry for the latest version unless those variables are set (code read). The planted marker was never sent. Nothing enforces the UAG variables when you run `openspec` directly; `openspec config set telemetry.enabled false` turns telemetry off for your user account, a global change for you to make.

**Enforcement boundary.** UAG's configuration applies where UAG runs the tool: in `scripts/verify_phase1b.py`, and where an agent follows the UAG instructions. Running the upstream tool directly, or from another environment, is outside that boundary, and nothing in UAG stops it. OpenSpec's own default sends telemetry, so OpenSpec run without these variables sends it.

Dependencies: the 60 installed packages declare MIT, ISC, BlueOak-1.0.0 or BSD-3-Clause (package metadata, 2026-12-30).

## Upgrade of 2026-12-30

2.4.2 locked `tar` 7.5.24, for which Trivy reported 33 findings, 21 of them High. 2.5.0 locks `tar` 8.2.3. Trivy and `npm audit` found nothing in the new tree, at any severity.

- **Origin:** the package's hash equals the registry's and the subject of its SLSA provenance, which names the commit above. All 60 packages have a valid registry signature, 27 also an attestation. The Git tag itself is not signed.
- **Difference:** 26 files, read in full: editing of YAML files, a field `trackingFiles` in `instructions apply --json`, and templates. Telemetry and version check are byte for byte the same.
- `examples/openspec-demo/` was made with 2.4.2 and stays as it was. 2.5.0 validates and archives it.

## Conflicts and overlap

OpenSpec, Spec Kit (GOV-02) and GSD Core (GOV-04) are alternatives; `uag-profile.json` selects at most one. With OpenSpec selected it owns the proposal, spec deltas, design, tasks and archive; Superpowers keeps `test-driven-development` and `systematic-debugging`; UAG keeps completion claims and traceability.

## Limits

- Only Claude Code skills with `--scope project` and Linux x86-64 with Node 24 were tested.
- The prompt steps ran once, by one agent.
