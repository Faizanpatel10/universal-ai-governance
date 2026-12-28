# GOV-02 GitHub Spec Kit

**Status:** `INTEGRATED` in Phase 1B. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`.

| | |
|---|---|
| Upstream | [GitHub Spec Kit](https://github.com/github/spec-kit), the `specify` CLI and spec-driven development templates |
| Pin | release `v1.5.1` (2026-12-15), commit `76b80b5f439b7413978c2b28c752a09f92918b3e`; PyPI `specify-cli` 1.5.1, whose installed files have the same git blob ids as that commit (recorded in `../upstreams.lock.json`) |
| License | MIT, "Copyright GitHub, Inc." Nothing from it is copied into this repository; see *Licensing* below. |
| Cost and service | Free. No account and no hosted service. The workflow's prompt steps use your coding agent's model. |
| Runtime | Upstream requires Python 3.11 or later. Tested here only with CPython 3.14 on Linux x86-64, the only platform the 42 hash-locked wheels in `runtime/requirements.lock` are for; any other is unverified |
| Observed | 2026-12-27 |

## What is integrated

1. **The CLI, as released.** `scripts/upstreams.py fetch` creates a virtual environment in the cache and installs `runtime/requirements.lock` with `--require-hashes --only-binary :all: --no-deps`, so no source build or install script runs. `upstreams.py verify` compares the installed versions and files with the lock.
2. **The workflow, run once from start to finish** on `examples/spec-kit-demo/`: constitution, specify (with the quality checklist), plan (research, data model, contract, quickstart), tasks, implement test-first, and converge. The prompt steps were carried out by the implementing agent through the skills that `specify init` installed; the deterministic steps are the upstream scripts.
3. **Machine checks Spec Kit lacks.** `scripts/spec_trace.py` requires every `FR-NNN` in `spec.md` to have a done task in `tasks.md`, a required test that names it and an accepted claim from `scripts/check_completion.py`. `scripts/workflow_profile.py` rejects a project that selects more than one specification workflow.
4. **Verification.** `scripts/verify_phase1b.py` (criterion `spec_kit_workflow`) runs `specify init` on copies of the sample, runs the upstream `check-prerequisites.sh` gate (and shows it fails without `tasks.md`), runs the tests, and shows that an untraced requirement, an open task, a missing claim and a test that does not name its requirement are rejected.

## Instructions versus machine checks

| Spec Kit step | What it is | Checked by a machine here |
|---|---|---|
| `/speckit-constitution`, `/speckit-specify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-implement`, `/speckit-analyze`, `/speckit-converge` | Prompts for the coding agent | Only their results: the upstream gate and `spec_trace.py` |
| `check-prerequisites.sh --require-tasks` | Upstream script | Yes, fails without the plan or tasks |
| Requirement to test traceability | Asked for by the prompts | Yes, by `spec_trace.py` |
| "Tests pass" | Asked for by `/speckit-implement` | Yes, by `check_completion.py`, with a failing run first |

## Installing it yourself

Upstream installs the CLI globally with `uv tool install` or `pipx`; that is a global change and needs your approval. The way used here stays inside a cache directory:

```sh
python3 scripts/upstreams.py fetch --cache DIR GOV-02
cd your-project && DIR/GOV-02/venv/bin/specify init --here --integration claude --script sh
```

`specify init` works offline from files bundled in the package. In a project that already has a constitution, `specify init --here --force` keeps `.specify/memory/constitution.md` and `.specify/feature.json` (tested). Its `.specify/.gitignore` excludes `feature.json`; `spec_trace.py` then uses the only `specs/<feature>/`.

## Uninstalling

`specify integration uninstall claude` removes the Claude Code skill files that init recorded in its manifest and keeps `.specify/`, which holds your constitution. `scripts/verify_phase1b.py` (criterion `install_uninstall`) installs and uninstalls in a throwaway project and home and fails unless what is left is exactly this list. The home directory is not changed.

### Left after removal

- `project:.specify/**`: scripts, templates, the constitution, the workflow registry and the integration manifest.

To remove Spec Kit completely, delete `.specify/` (copy out `memory/constitution.md` first if you want it) and remove the package or virtual environment. `specs/` is your own work and is not touched.

## Network and data

Observed with the planted-marker capture in `verify_phase1b.py` (criterion `offline_exposure`), which records and blocks every outbound call:

- `specify init`, `specify version` and the scripts made no network call.
- `specify self check` asks `api.github.com` for the latest release. It sends no project content. It runs only when typed: it is not part of the workflow, and UAG never runs it.
- Extension, preset and integration catalogs are fetched from GitHub only when catalog commands run (code read, not exercised). `GITHUB_TOKEN` is used if set.

The planted marker was never sent. UAG's configuration of Spec Kit is to use only `specify init` with the flags under *Installing it yourself*, the scripts and the agent skills; with it, nothing was sent.

**Enforcement boundary.** UAG's configuration applies where UAG runs the tool: in `scripts/verify_phase1b.py`, and where an agent follows the UAG instructions. Running the upstream tool directly, or from another environment, is outside that boundary, and nothing in UAG stops it.

## Conflicts and overlap

Spec Kit, OpenSpec (GOV-06) and GSD Core (GOV-04) are alternatives. A project's `uag-profile.json` selects at most one; with Spec Kit selected, Spec Kit owns specification, planning, tasks and workflow verification, Superpowers keeps `test-driven-development` and `systematic-debugging`, and UAG keeps completion claims and traceability.

The optional git extension creates branches and commits through hooks, which needs the owner's approval under rule H-01; it was not installed.

## Licensing

The sample's constitution, specification, plan and tasks follow the structure of Spec Kit's MIT-licensed templates and are rewritten for the sample; the README in `examples/spec-kit-demo/` states the license. `upstreams.py vendored` reports any verbatim copy of an upstream file in this repository.

Dependencies, from the metadata of the 42 locked wheels (2026-12-27): all declare MIT, BSD, Apache-2.0, ISC or PSF licenses except `pathspec` (MPL-2.0, file-level copyleft, whose obligations apply when its files are distributed; UAG distributes none) and `specify-cli` itself, whose metadata declares no license and whose bundled license file is the MIT license above.

## Limits

- Only Claude Code's skills layout and Linux x86-64 with CPython 3.14 were tested. The lock holds wheels for that platform only.
- The prompt steps were run once by one agent. Nothing shows that another agent, or a later run, follows them.
