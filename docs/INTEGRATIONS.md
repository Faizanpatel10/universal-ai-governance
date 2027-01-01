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

There is no plug-in interface: an integration is a change of the framework, made in a fork or proposed as a pull request. If you only want another tool to run in your project, run it in your own scripts or CI. `check_completion.py run` can keep its output as an observation, which supports no completion claim.

**The inventory is fixed.** `scripts/validate_inventory.py` requires exactly these 21 in groups of 6, 7 and 8. Adding one to the framework changes that requirement, which only the repository owner may approve. In a fork, that is you.

1. **Assess it first.** License of the exact version and of what comes with it, what it sends over the network, whether installing runs scripts or writes outside one directory, and how to remove it. These are the assessment fields of a registry entry.
2. **Pin it.** Add an entry to the group's lock file, `integrations/upstreams*.lock.json`, with `kind` (`git`, `pip`, `npm`, `nuget`, `dotnet` or `binary`), the URL, the exact version or commit, the license and the hashes. Package tools need a fully locked runtime under `integrations/NAME/runtime/`. Install scripts stay disabled. A new lock file must be listed in `LOCKS` in `scripts/upstreams.py`.
3. **Write an adapter** in `scripts/`. Start it with the same `secure_start` block as the other programs. Run the pinned copy from the cache, on a copy of the project, without network where the tool allows it. Judge the tool's machine-readable output. Nothing ran, skipped, not understood or not available is never `PASS`. Plant something the tool must find, so that a silent tool is noticed.
4. **Connect it.** Profile settings in `scripts/safe_documents.py` (an unknown setting is refused), selection in `scripts/uag.py`, and, if it can support completion claims, a result format in `scripts/check_completion.py`.
5. **Show that it catches a defect.** A sample where the correct version passes and a broken one fails, unit tests, and an entry in `scripts/fault_inject.py` for each safeguard.
6. **Register and document it.** Registry entry, group README table, [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), an `integrations/NAME/README.md` with pin, license, cost, network use, removal and limits, and a row in the matrix above. `scripts/validate_inventory.py` compares the registry with the lock files.
7. **Record evidence.** A status above `INVENTORIED` needs its own evidence record for each step; see [verification](../verification/README.md). Do not write such a record by hand.

A change of `scripts/`, policies or lock files is a protected change. See [CONTRIBUTING.md](../CONTRIBUTING.md) for what the checks demand of it.
