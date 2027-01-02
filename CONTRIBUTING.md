# Contributing

This is a public preview with one maintainer. Bug reports, reproductions and pull requests are welcome. Report security problems as [SECURITY.md](SECURITY.md) describes, not in a public issue with details.

Contributions are accepted under the [MIT license](LICENSE) of this repository, as GitHub's terms provide for contributions to a licensed repository.

## Before you start

- [governance/RULES.md](governance/RULES.md) binds every change, whoever or whatever writes it.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) separates what exists from what is planned.
- [docs/LIMITATIONS.md](docs/LIMITATIONS.md) lists what is already known.

## Set up

Use a full clone: checks read the history. You need Linux on x86-64, Git and CPython 3.14, which the tools are locked for and every recorded run used. Some checks also need Node.js 24, util-linux `unshare`, iproute2's `ip`, `gh` and `jq`, and a local Docker daemon. The pinned tools go into a directory outside the repository:

```sh
python3 -I -S scripts/upstreams.py fetch --cache DIR      # network, several gigabytes
python3 -I -S scripts/trivy_database.py fetch --cache DIR # network
```

Nothing needs a global installation.

## Checks before a pull request

```sh
python3 -I -S scripts/validate_inventory.py
python3 -I -S scripts/integration_registry.py check
python3 -I -S scripts/agent_instructions.py check
python3 -m unittest discover -s tests -v
python3 -I -S scripts/fault_inject.py                     # do the tests catch broken checks? slow
python3 -I -S scripts/enforce.py run --project . --report /tmp/enforcement.json --cache DIR
python3 -I -S scripts/supply_chain.py run --project . --report /tmp/supply-chain.json --cache DIR
```

To run what CI runs, with the gate, on two clean clones, one of the revision you branch from and one of your commit:

```sh
python3 -I -S BASE/scripts/ci.py run --base BASE --candidate CANDIDATE --cache DIR --results OUT
```

A run on your computer is not evidence that GitHub ran anything.

## What the checks demand of a change

**Every changed file must be listed.** `tests/test_phase5_changes.py` compares the files with a fixed baseline commit. Apart from `docs/`, `README.md` and the release report, each file that differs must be in `verification/phase-6-changes.json` with its SHA-256 before and after and the reason; otherwise the tests fail, here and in CI. The name of the test is historical. To list a change:

```sh
git show BASE_COMMIT:PATH | sha256sum    # "before"; null for a new file. BASE_COMMIT is BASELINE in the test
sha256sum PATH                           # "after"
sha256sum verification/phase-6-changes.json   # put this into LIST_SHA256 in the test
```

The list says what changed, not that anybody approved it.

**Protected files need the owner.** Workflows, `governance/`, `scripts/`, `03-independent-enforcement/`, acceptance criteria, agent files, profiles, requirements and lock files are listed in `governance/ci-policy.json`. For a pull request that changes one, the gate and `uag/verdict` fail until the owner approves that commit. That is intended.

**Never make a check pass by weakening it.** Do not delete, skip or disable a test. Do not change acceptance criteria, the required inventory, a verifier or its recorded digests, or add an exception, in order to make something pass. Report the finding instead.

**Show that a new safeguard works.** A test that fails when the safeguard is removed, and an entry in `scripts/fault_inject.py`.

## Other conventions

- `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `opencode.json` and `.agents/rules/uag-governance.md` are generated. Edit `governance/instructions/`, then run `python3 -I -S scripts/agent_instructions.py generate`.
- No secrets, personal data or local filesystem paths. The repository is public.
- No third-party code. Upstream tools are referenced and pinned. Links to repositories on GitHub are limited to the 21 upstreams and this one.
- Say what was run and what was not. Do not type test counts into documents; point to the record or the log.
- Adding an upstream tool, which needs no change of a program: [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md#adding-an-integration).
- Making a release: [docs/RELEASING.md](docs/RELEASING.md).
