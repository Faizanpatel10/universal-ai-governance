# Third-party notices

**This repository contains no third-party source code.** It links to the projects below. `python3 scripts/upstreams.py vendored --cache DIR` reports any file that is identical to a file of a pinned upstream. Each is the property of its authors and is governed by its own license.

Identifiers reflect the root license file of each repository as observed on 2026-12-26. Except where stated under *Versions used*, subdirectories, bundled assets, dependencies, rule sets, hosted services and trademarks have not been reviewed. Check the upstream terms before installing or redistributing anything.

| Project | License |
|---|---|
| [Superpowers](https://github.com/obra/superpowers) | MIT |
| [GitHub Spec Kit](https://github.com/github/spec-kit) | MIT |
| [Context7](https://github.com/upstash/context7) | MIT |
| [GSD Core](https://github.com/open-gsd/gsd-core) | MIT |
| [AGENTS.md](https://github.com/agentsmd/agents.md) | MIT |
| [OpenSpec](https://github.com/Fission-AI/OpenSpec) | MIT |
| [Stryker.NET](https://github.com/stryker-mutator/stryker-net) | Apache-2.0 |
| [Mutmut](https://github.com/boxed/mutmut) | BSD-3-Clause |
| [StrykerJS](https://github.com/stryker-mutator/stryker-js) | Apache-2.0 |
| [Hypothesis](https://github.com/HypothesisWorks/hypothesis) | MPL-2.0 |
| [Playwright](https://github.com/microsoft/playwright) | Apache-2.0 |
| [Testcontainers for .NET](https://github.com/testcontainers/testcontainers-dotnet) | MIT |
| [Schemathesis](https://github.com/schemathesis/schemathesis) | MIT |
| [Pre-commit](https://github.com/pre-commit/pre-commit) | MIT |
| [GitHub Actions Runner](https://github.com/actions/runner) | MIT |
| [Act](https://github.com/nektos/act) | MIT |
| [Conftest](https://github.com/open-policy-agent/conftest) | Apache-2.0 |
| [Semgrep](https://github.com/semgrep/semgrep) | LGPL-2.1 |
| [Gitleaks](https://github.com/gitleaks/gitleaks) | MIT |
| [Trivy](https://github.com/aquasecurity/trivy) | Apache-2.0 |
| [Promptfoo](https://github.com/promptfoo/promptfoo) | MIT |

Semgrep's registry rules are separate from the engine and use Semgrep Rules License v1.0. None are included here.

## Versions used

Phases 1A and 1B fetch these into a cache outside the repository and run or read them there. The license file of each was read at the version named. Hashes are in `01-ai-governance/integrations/upstreams.lock.json`.

| Upstream | Version | License holder |
|---|---|---|
| Superpowers | 7.1.0, commit `522986dabe61efd8bee711a6ffe30df679cf6195` | Copyright (c) 2025 Jesse Vincent |
| Context7 MCP server | npm `@upstash/context7-mcp` 4.9.20, source commit `3925157a3b3e931f5e8fc8538d2c6ba73568f2b8` | Copyright (c) 2021 Upstash, Inc. |
| AGENTS.md | commit `d001185d792eb6402a58e4cbef1c228b309ec25d` | Copyright (c) 2025 OpenAI |
| GitHub Spec Kit | PyPI `specify-cli` 1.5.1, source commit `76b80b5f439b7413978c2b28c752a09f92918b3e` | Copyright GitHub, Inc. |
| GSD Core | npm `@opengsd/gsd-core` 1.26.0, source commit `c155d2a20a4fab25fece28eb36655259b918cd8d` | Copyright (c) 2026 Open GSD |
| OpenSpec | npm `@fission-ai/openspec` 2.4.2, source commit `4f28a56a994ddbcdd647c1639036ab8c8b6d62a6` | Copyright (c) 2025 FISSION AI INC |

- The generated agent files are this project's own text. No upstream template or skill text is copied into them.
- `01-ai-governance/integrations/context7/runtime/package-lock.json` lists the names, versions and hashes of Context7's npm dependencies. The packages are not included, and their licenses have not been reviewed one by one.
- The hosted Context7 service has its own terms at https://context7.com. The MIT license does not cover it.
- The lock files under `01-ai-governance/integrations/{spec-kit,gsd-core,openspec}/runtime/` list names, versions and hashes of the dependencies. The packages are not included. One GSD Core dependency, `@anthropic-ai/claude-agent-sdk`, is under Anthropic's commercial terms ("SEE LICENSE IN README.md"), not an open-source license; the others' licenses were not reviewed one by one.
- `examples/spec-kit-demo/`, `examples/gsd-core-demo/` and `examples/openspec-demo/` contain files that follow the structure of the MIT-licensed templates of Spec Kit, GSD Core and OpenSpec, rewritten for each sample. Each sample's README names the template's license and holder. The scaffolds those tools generate are not committed; the verifier regenerates them in throwaway copies.
- OpenSpec's telemetry service (PostHog at edge.openspec.dev) has its own terms; UAG runs OpenSpec with telemetry off.

If code is ever copied from any project, add its copyright and license text here first.
