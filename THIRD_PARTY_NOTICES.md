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

Phase 1A fetches these into a cache outside the repository and runs or reads them there. The license file of each was read at the version named. Hashes are in `01-ai-governance/integrations/upstreams.lock.json`.

| Upstream | Version | License holder |
|---|---|---|
| Superpowers | 7.1.0, commit `522986dabe61efd8bee711a6ffe30df679cf6195` | Copyright (c) 2025 Jesse Vincent |
| Context7 MCP server | npm `@upstash/context7-mcp` 4.9.20, source commit `3925157a3b3e931f5e8fc8538d2c6ba73568f2b8` | Copyright (c) 2021 Upstash, Inc. |
| AGENTS.md | commit `d001185d792eb6402a58e4cbef1c228b309ec25d` | Copyright (c) 2025 OpenAI |

- The generated agent files are this project's own text. No upstream template or skill text is copied into them.
- `01-ai-governance/integrations/context7/runtime/package-lock.json` lists the names, versions and hashes of Context7's npm dependencies. The packages are not included, and their licenses have not been reviewed one by one.
- The hosted Context7 service has its own terms at https://context7.com. The MIT license does not cover it.

If code is ever copied from any project, add its copyright and license text here first.
