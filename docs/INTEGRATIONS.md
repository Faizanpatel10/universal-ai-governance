# The 21 integrations

All 21 upstream projects are reached from this one repository. Each is pinned to an exact version in a lock file, fetched into a cache outside the repository, and run from there. No upstream code is copied here.

```sh
python3 -I -S scripts/upstreams.py fetch  --cache DIR            # all of them; network, several gigabytes
python3 -I -S scripts/upstreams.py fetch  --cache DIR ENF-18     # or only the ones you name
python3 -I -S scripts/upstreams.py verify --cache DIR            # present and unaltered?
```

In a project set up with `uag.py`, `governance/uag.py fetch` gets only what the profile selects.

## Matrix

**Status.** Every entry is `INTEGRATED` in [the registry](../governance/upstream-registry.json), with verification `NOT_RUN`. **None is `VERIFIED`**: that is a separate decision of the owner, and it has not been made.

**Recorded run.** The linked file says which verifier ran the real upstream, on which commit, with what result. The verifiers were written by the author of the code, so this is not independent, and it describes that commit, not the files of today.

All recorded runs are on Linux x86-64. Other platforms are unverified for every entry.

### AI governance

| ID | Tool | Pinned | Use it from your project | Recorded run |
|---|---|---|---|---|
| GOV-01 | [Superpowers](../01-ai-governance/integrations/superpowers/README.md) | 7.1.0 | Install the plugin in your Claude Code from the pinned checkout, for one project. The agent files name its skills. Instructions only | [Phase 1B](../verification/evidence/phase-1b/registry/GOV-01-INTEGRATED.json) |
| GOV-02 | [GitHub Spec Kit](../01-ai-governance/integrations/spec-kit/README.md) | 1.5.1 | `specify init` from the cache; select `spec-kit` in the profile | [Phase 1B](../verification/evidence/phase-1b/registry/GOV-02-INTEGRATED.json) |
| GOV-03 | [Context7](../01-ai-governance/integrations/context7/README.md) | 4.9.20 | `scripts/context7_lookup.py` from the framework. Hosted service, off by default | [Phase 1B](../verification/evidence/phase-1b/registry/GOV-03-INTEGRATED.json) |
| GOV-04 | [GSD Core](../01-ai-governance/integrations/gsd-core/README.md) | 1.26.0 | Its installer from the cache, with `--local`; select `gsd-core` in the profile | [Phase 1B](../verification/evidence/phase-1b/registry/GOV-04-INTEGRATED.json) |
| GOV-05 | [AGENTS.md](../01-ai-governance/integrations/agents-md/README.md) | commit `d001185` | `uag.py install` writes the files | [Phase 1B](../verification/evidence/phase-1b/registry/GOV-05-INTEGRATED.json) |
| GOV-06 | [OpenSpec](../01-ai-governance/integrations/openspec/README.md) | 2.5.0 | `openspec init --scope project` from the cache, telemetry off; select `openspec` in the profile | [Remediation, 2026-12-30](../verification/evidence/remediation-2026-12-30/registry/GOV-06-INTEGRATED.json) |

Spec Kit, GSD Core and OpenSpec are alternatives: a project selects at most one.

### Testing and validation

| ID | Tool | Pinned | Use it from your project | Recorded run |
|---|---|---|---|---|
| TEST-07 | [Stryker.NET](../02-testing-and-validation/integrations/stryker-net/README.md) | 5.2.0 | `testing`: language `dotnet` | [Phase 2A](../verification/evidence/phase-2a/registry/TEST-07-INTEGRATED.json) |
| TEST-08 | [Mutmut](../02-testing-and-validation/integrations/mutmut/README.md) | 3.10.0 | `testing`: language `python` | [Phase 2A](../verification/evidence/phase-2a/registry/TEST-08-INTEGRATED.json) |
| TEST-09 | [StrykerJS](../02-testing-and-validation/integrations/stryker-js/README.md) | 10.3.0 | `testing`: language `javascript`, Mocha | [Phase 2A](../verification/evidence/phase-2a/registry/TEST-09-INTEGRATED.json) |
| TEST-10 | [Hypothesis](../02-testing-and-validation/integrations/hypothesis/README.md) | 6.179.0 | `testing`: tool `hypothesis` | [Phase 2A](../verification/evidence/phase-2a/registry/TEST-10-INTEGRATED.json) |
| TEST-11 | [Playwright](../02-testing-and-validation/integrations/playwright/README.md) | 1.66.1 | `testing`: capability `web-ui`. Chrome Headless Shell only | [Phase 2B](../verification/evidence/phase-2b/registry/TEST-11-INTEGRATED.json) |
| TEST-12 | [Testcontainers for .NET](../02-testing-and-validation/integrations/testcontainers/README.md) | 4.17.0 | `testing`: capability `service-integration`. Needs Docker | [Remediation, 2026-12-30](../verification/evidence/remediation-2026-12-30/registry/TEST-12-INTEGRATED.json) |
| TEST-13 | [Schemathesis](../02-testing-and-validation/integrations/schemathesis/README.md) | 4.36.5 | `testing`: capability `http-api`, OpenAPI file | [Phase 2B](../verification/evidence/phase-2b/registry/TEST-13-INTEGRATED.json) |

### Independent enforcement

| ID | Tool | Pinned | Use it from your project | Recorded run |
|---|---|---|---|---|
| ENF-14 | [pre-commit](../03-independent-enforcement/integrations/pre-commit/README.md) | 4.7.0 | `governance/uag.py run local_hook install`, on request only; [fetch it first](GETTING_STARTED.md#configure) | [Phase 3A](../verification/evidence/phase-3a/registry/ENF-14-INTEGRATED.json) |
| ENF-15 | [GitHub Actions Runner](../03-independent-enforcement/integrations/actions-runner/README.md) | 2.339.1 | **Not a per-project tool.** `scripts/runner_check.py` checks the pinned runner; GitHub's hosted runners run workflows | [Phase 3B](../verification/evidence/phase-3b/registry/ENF-15-INTEGRATED.json), locally |
| ENF-16 | [Act](../03-independent-enforcement/integrations/act/README.md) | 0.2.99 | `scripts/local_ci.py run --project DIR --workflow FILE`, for workflows without downloaded actions. Needs Docker | [Phase 3B](../verification/evidence/phase-3b/registry/ENF-16-INTEGRATED.json) |
| ENF-17 | [Conftest](../03-independent-enforcement/integrations/conftest/README.md) | 0.71.1 | `enforcement` section | [Phase 3A](../verification/evidence/phase-3a/registry/ENF-17-INTEGRATED.json) |
| ENF-18 | [Semgrep](../03-independent-enforcement/integrations/semgrep/README.md) | 1.190.0 | `enforcement` section, with this repository's rules | [Phase 3A](../verification/evidence/phase-3a/registry/ENF-18-INTEGRATED.json) |
| ENF-19 | [Gitleaks](../03-independent-enforcement/integrations/gitleaks/README.md) | 8.30.1 | `enforcement` section | [Phase 3A](../verification/evidence/phase-3a/registry/ENF-19-INTEGRATED.json) |
| ENF-20 | [Trivy](../03-independent-enforcement/integrations/trivy/README.md) | 0.77.0 | `supply_chain` section | [Phase 3B](../verification/evidence/phase-3b/registry/ENF-20-INTEGRATED.json) |
| ENF-21 | [Promptfoo](../03-independent-enforcement/integrations/promptfoo/README.md) | 0.128.0 | `ai_evaluation` section | [Phase 3B](../verification/evidence/phase-3b/registry/ENF-21-INTEGRATED.json) |

The workflows of this repository run on GitHub. Ready-made workflows for other projects are not included.

## Adding an integration

The 21 are fixed. Further integrations go into a registry of their own, [`governance/integration-extensions.json`](../governance/integration-extensions.json), which is empty today. **Adding one means adding data: no program of the framework changes.** `scripts/integration_registry.py` checks the entry, fetches and verifies the pinned upstream, and writes the evidence for its status.

| | The 21 built-in ones | Added ones |
|---|---|---|
| Registry | `governance/upstream-registry.json` | `governance/integration-extensions.json` |
| Pins | `integrations/upstreams*.lock.json` of each group | `pin` in the same entry |
| IDs | `GOV-01` to `ENF-21` | `EXT-` and a name |
| Checked by | `validate_inventory.py` | `integration_registry.py check`, here and in CI |
| Fetched by | `upstreams.py`, `uag.py fetch` | `integration_registry.py fetch`, only the ones you name |
| Run by the framework | through their adapters | **never** |

**Registering a tool does not make the framework run it.** An entry has no field for a command, a module or a hook, and an unknown field is refused. No profile can select an added integration, and its output supports no completion claim. You can run the pinned copy yourself from the cache; `check_completion.py run` can keep the output as an observation. To have the framework run and judge it, write [an adapter](#having-the-framework-run-it).

**An addition cannot touch the 21.** The address, name, package or release archive of a built-in integration is refused, so an entry cannot stand in for one. A copy under another name and address is not recognized; that is for the reviewer. `scripts/validate_inventory.py` still requires exactly the 21 in groups of 6, 7 and 8 and does not read the new registry. Changing those needs the repository owner. In a fork, that is you.

### Steps

1. **Assess it first.** License of the exact version and of what comes with it, what it sends over the network, whether installing runs scripts or writes outside one directory, and how to remove it. These are the nine fields of `assessment`. What you do not know yet stays in `not_yet_assessed`; an entry with open fields can have no pin.
2. **Add the entry**, as below, with the status you aim for, `CONFIGURED` at most.
3. **Add its folder**, `CATEGORY/integrations/ID/`: a `README.md` with cost, network use, removal and limits and, for `npm` and `pip`, the locked runtime in `runtime/`.
4. **Fetch and record.** `record` verifies the copy in the cache and writes one evidence file for each step up to the status. List these files under `evidence`.

   ```sh
   python3 -I -S scripts/integration_registry.py fetch  --cache DIR EXT-example-linter   # network
   python3 -I -S scripts/integration_registry.py record --cache DIR EXT-example-linter
   python3 -I -S scripts/integration_registry.py check
   python3 -I -S scripts/integration_registry.py vendored --cache DIR                    # nothing copied into the repository?
   ```
5. **Open a pull request.** The registry, the lock files and the evidence are compared like every other change, and the first two are protected: see [CONTRIBUTING.md](../CONTRIBUTING.md). The `dependencies` check also scans the new lock files for known vulnerabilities.

**Put the upstream's GitHub address into the registry only.** The phase verifiers refuse links to other repositories than the 21 in any Markdown file. The same goes for a row in `THIRD_PARTY_NOTICES.md`: license and holder of an added integration are in its entry.

**A new version** is a changed `pin`, and a changed runtime lock where there is one. The old evidence then counts for nothing (`E_STALE`) until you fetch and `record` again. **To remove one**, delete its entry, its folder and its evidence files.

### Example

An invented tool, with every required field:

```json
{
  "id": "EXT-example-linter",
  "name": "Example Linter",
  "url": "https://example.invalid/tools/example-linter",
  "category": "03-independent-enforcement",
  "intended_capability": "Style checks for configuration files",
  "integration_status": "CONFIGURED",
  "verification_status": "NOT_RUN",
  "license_status": "REVIEWED",
  "license_spdx": "MIT",
  "license_holder": "Copyright (c) 2026 Example Linter authors",
  "pin": {
    "kind": "pip",
    "package": "example-linter",
    "version": "1.4.2",
    "files": {"example_linter/main.py": "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"}
  },
  "not_yet_assessed": [],
  "assessment": {
    "installation_methods": "2027-01-02: PyPI. Used here: one hash-locked wheel in a virtual environment inside the cache.",
    "supported_platforms_and_languages": "2027-01-02, package metadata at 1.4.2: Python 3.10 or later. Tried on Linux x86-64 only.",
    "supported_coding_agents": "2027-01-02: independent of the coding agent; a command-line tool.",
    "external_service_requirements": "2027-01-02: none found in its documentation.",
    "free_and_paid_limits": "2027-01-02: free, MIT.",
    "compatibility_requirements": "2027-01-02: none found.",
    "full_integration_risk_review": "2027-01-02: loads plug-ins named in a project's configuration, so run it on trusted projects only.",
    "overlap": "2027-01-02: none with the 21.",
    "integration_strategy": "2027-01-02: reference the pinned release, never vendor it."
  },
  "evidence": [
    "verification/evidence/integrations/EXT-example-linter-RESEARCHED.json",
    "verification/evidence/integrations/EXT-example-linter-PLANNED.json",
    "verification/evidence/integrations/EXT-example-linter-CONFIGURED.json"
  ]
}
```

Its `03-independent-enforcement/integrations/EXT-example-linter/runtime/requirements.lock`:

```text
example-linter==1.4.2 --hash=sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
```

Optional fields: `license_note`, `risk_notes` (a list), `status_note`, and `status_reason`, which `BLOCKED` and `NOT_APPLICABLE` need.

### Pins

| `kind` | Fields besides `files` | What is fetched |
|---|---|---|
| `git` | `ref`, `commit` | The repository at `url`, checked out at the full commit |
| `npm` | `package`, `version`, `integrity`; optional `omit_optional` | `runtime/package-lock.json`, with install scripts disabled. Every package needs a SHA-512 and must come from the npm registry |
| `pip` | `package` in its normalized form, `version` | `runtime/requirements.lock`: wheels only, each line `name==version --hash=sha256:...` |
| `binary` | `version`, `archive` with `url` and `sha256` | A `.tar.gz`, `.tgz` or `.tar.xz` release archive |

`files` names files whose hashes are compared after each fetch and by each `verify`: Git blob ids (`git hash-object FILE`) for `git` and `pip`, SHA-256 for `npm` and `binary`. Name the program itself and its license. All kinds but `git` may also state a `source_commit`.

Not possible as an addition: .NET packages, container images, browsers and `.zip` archives. They need a change of `scripts/upstreams.py`.

### Statuses

`INVENTORIED` is listed and not assessed, and needs no evidence. `RESEARCHED`, `PLANNED` and `CONFIGURED` need the files that `record` writes. They say that findings are recorded and that the pinned copy was there and unaltered, not that the findings are right. `INTEGRATED` and `VERIFIED` need evidence of a real run as well, which `record` cannot give, in the [format for the registry](../verification/README.md) with the `definition` that `record` also writes. Do not write such a file by hand.

### Having the framework run it

This is a change of the framework's programs, and a reviewed one on purpose.

1. **Write an adapter** in `scripts/`. Start it with the same `secure_start` block as the other programs. Run the pinned copy from the cache, on a copy of the project, without network where the tool allows it. Judge the tool's machine-readable output. Nothing ran, skipped, not understood or not available is never `PASS`. Plant something the tool must find, so that a silent tool is noticed.
2. **Connect it.** Profile settings in `scripts/safe_documents.py` (an unknown setting is refused), selection in `scripts/uag.py`, and, if it can support completion claims, a result format in `scripts/check_completion.py`.
3. **Show that it catches a defect.** A sample where the correct version passes and a broken one fails, unit tests, and an entry in `scripts/fault_inject.py` for each safeguard.

A change of `scripts/`, policies or lock files is a protected change. See [CONTRIBUTING.md](../CONTRIBUTING.md) for what the checks demand of it.
