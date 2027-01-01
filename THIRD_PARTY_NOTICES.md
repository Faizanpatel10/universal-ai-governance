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

Phases 1A to 3B fetch these into a cache outside the repository and run or read them there. The license file of each was read at the version named. Hashes are in the `upstreams.lock.json` of `01-ai-governance/integrations/` and `02-testing-and-validation/integrations/`, for Phase 2B in `upstreams-2b.lock.json` of the latter, and for Phases 3A and 3B in `upstreams.lock.json` and `upstreams-3b.lock.json` of `03-independent-enforcement/integrations/`.

| Upstream | Version | License holder |
|---|---|---|
| Superpowers | 7.1.0, commit `522986dabe61efd8bee711a6ffe30df679cf6195` | Copyright (c) 2025 Jesse Vincent |
| Context7 MCP server | npm `@upstash/context7-mcp` 4.9.20, source commit `3925157a3b3e931f5e8fc8538d2c6ba73568f2b8` | Copyright (c) 2021 Upstash, Inc. |
| AGENTS.md | commit `d001185d792eb6402a58e4cbef1c228b309ec25d` | Copyright (c) 2025 OpenAI |
| GitHub Spec Kit | PyPI `specify-cli` 1.5.1, source commit `76b80b5f439b7413978c2b28c752a09f92918b3e` | Copyright GitHub, Inc. |
| GSD Core | npm `@opengsd/gsd-core` 1.26.0, source commit `c155d2a20a4fab25fece28eb36655259b918cd8d` | Copyright (c) 2026 Open GSD |
| OpenSpec | npm `@fission-ai/openspec` 2.5.0, source commit `7c853de78c51fc31a2728296f38eae754b9798d5` | Copyright (c) 2025 FISSION AI INC |
| Stryker.NET | NuGet `dotnet-stryker` 5.2.0, source commit `66294b6cc0c2e924fa03e974d62c09b9ed82c6da` | Package authors: Richard Werkman, Rouke Broersma |
| .NET SDK, used to run Stryker.NET | 10.0.405, MIT | Copyright (c) .NET Foundation and Contributors |
| Mutmut | PyPI `mutmut` 3.10.0, source commit `b533ee208f1c6e84e39f240e41c4d0d6b02ba002` | Copyright (c) 2016, Anders Hovmöller |
| StrykerJS | npm `@stryker-mutator/core` 10.3.0, source commit `5e55519553f447357b271a80fb38133e25a99b27` | Package author: Simon de Lang |
| Hypothesis | PyPI `hypothesis` 6.179.0, source commit `fc3219318476d7782c13184865b0cbaedc9274fc` | Copyright (c) 2013, David R. MacIver |
| Playwright | npm `@playwright/test` 1.66.1, source commit `4222ebe7f99e30789ee65f29b14ac9f29f7ff9bd` | Portions Copyright (c) Microsoft Corporation; Portions Copyright 2017 Google Inc. |
| Chrome Headless Shell, used by Playwright | 161.0.8219.4, BSD-3-Clause and others | The Chromium Authors |
| Testcontainers for .NET | NuGet `Testcontainers` 4.17.0, source commit `5edbe99a009d1d3bafaeec4ff4f45b85745b291f` | Copyright (c) 2019 - 2026 Andre Hofmeister and other authors |
| PostgreSQL container image, used by the Testcontainers sample | `cgr.dev/chainguard/postgres@sha256:9d61bccf8e7292b5070963cef86789c34e0e0528fb8979fdc2e83a3a41ccb9d9`, PostgreSQL License | The PostgreSQL Global Development Group; published by Chainguard; Wolfi packages have their own licenses |
| Schemathesis | PyPI `schemathesis` 4.36.5, source commit `f4fa60971962d6e25fb2e7d90812718e2cd1e582` | Copyright (c) 2020-2026 Dmitry Dygalo & Schemathesis.io |
| pre-commit | PyPI `pre-commit` 4.7.0, source commit `65bb884a567e8be6adc51e8bfbcf26f708eb35a2` | Copyright (c) 2014 pre-commit dev team: Anthony Sottile, Ken Struys |
| Conftest | release archive 0.71.1, with Open Policy Agent 1.21.1 (Apache-2.0), source commit `8f7ac015cb51d81992f2ffbe2b0c1451fd05d1c5` | Copyright (C) 2019 Gareth Rushgrove |
| Semgrep | PyPI `semgrep` 1.190.0, source commit `59a2f3607a3f960ceec6f7e7f1d2b48292d15e68` | Semgrep Inc.; LGPL-2.1, the package metadata says LGPL-2.1-or-later |
| Gitleaks | release archive 8.30.1, source commit `83d9cd684c87d95d656c1458ef04895a7f1cbd8e` | Copyright (c) 2019 Zachary Rice |
| GitHub Actions Runner | release archive 2.339.1, source commit `2c08e0f25a4a47d58d3b7a04f70bb13cd84861e6` | Copyright (c) 2019 GitHub |
| Act | release archive 0.2.99, source commit `9ae6f10002ba61c3af7112d2a2df1458e22d872a` | Copyright (c) 2019 |
| Python container image, used by act's fixtures | `cgr.dev/chainguard/python@sha256:c6925a0e006d1af22d2aef250d0dc6720b0d58c183860c2f34ab67c5887e24fb`, Python Software Foundation License | Python Software Foundation; published by Chainguard; Wolfi packages have their own licenses |
| Python container image, scanned to test the scanner and never started | `python@sha256:4f79a90d95a1db6161796422967843b3f5ece7fd5c9b7347faa717f9492ddc8a`, Python Software Foundation License | Python Software Foundation; Alpine Linux packages have their own licenses |
| Trivy | release archive 0.77.0, source commit `4443afacf0ed5869ea54462418ba06d9aaecdc0d` | Copyright 2019-2020 Aqua Security Software Ltd. |
| Promptfoo | npm `promptfoo` 0.128.0, source commit `b6605ddad940b7768fcfae9a18258ca550fbaf2a` | Copyright (c) Promptfoo 2025 |

- The generated agent files are this project's own text. No upstream template or skill text is copied into them.
- `01-ai-governance/integrations/context7/runtime/package-lock.json` lists the names, versions and hashes of Context7's npm dependencies. The packages are not included. Reviewed by declared license only: MIT, Apache-2.0, ISC and BSD-3-Clause.
- The hosted Context7 service has its own terms at https://context7.com. The MIT license does not cover it.
- The lock files under `01-ai-governance/integrations/{spec-kit,gsd-core,openspec}/runtime/` list names, versions and hashes of the dependencies. The packages are not included. Reviewed by declared license only:
  - Spec Kit: MIT, MIT-0, BSD, Apache-2.0, ISC and PSF, plus `pathspec` (MPL-2.0). `specify-cli` declares no license in its metadata; its bundled license file is MIT.
  - GSD Core: MIT, ISC, BSD and Apache-2.0. One dependency, `@anthropic-ai/claude-agent-sdk`, is under Anthropic's commercial terms ("SEE LICENSE IN README.md"), **not an open-source license**. Its optional platform packages are listed in the lock and not installed.
  - OpenSpec: MIT, ISC, BSD-3-Clause and BlueOak-1.0.0.
- `examples/spec-kit-demo/`, `examples/gsd-core-demo/` and `examples/openspec-demo/` contain files that follow the structure of the MIT-licensed templates of Spec Kit, GSD Core and OpenSpec, written for each sample except for the parts named under [Templates in the sample projects](#templates-in-the-sample-projects). Each sample's README names the template's license and holder. The scaffolds those tools generate are not committed; the verifier regenerates them in throwaway copies.
- The lock files under `02-testing-and-validation/integrations/` and `examples/test-integrity/dotnet/` list names, versions and hashes of the test tools' dependencies, which are not included. Reviewed by declared license only: permissive ones, plus MPL-2.0 (Hypothesis) and CC-BY-4.0 (`caniuse-lite`, data used by StrykerJS). The Apache-2.0 texts of Stryker.NET and StrykerJS name no copyright holder, so the package authors are given above. `xunit.abstractions` declares its license by a link only.
- Playwright also carries a NOTICE file: it contains code derived from Puppeteer, under Apache-2.0. The file must be kept if Playwright is redistributed, which this repository does not do.
- The lock files under `02-testing-and-validation/integrations/{playwright,schemathesis}/runtime/` and `examples/integration-validation/service/` list names, versions and hashes of dependencies, which are not included. Reviewed by declared license only: permissive ones, the PostgreSQL License (Npgsql), and MPL-2.0 (Hypothesis, certifi). These Python packages declare theirs without a license expression, in older metadata fields: certifi (MPL-2.0), charset-normalizer, jsonschema_rs, markdown-it-py, mdurl, pluggy, PyYAML and rich (MIT), requests and sortedcontainers (Apache-2.0).
- `03-independent-enforcement/rules/` and `policies/` are this project's own Semgrep rules, sample code and Rego policies, under its MIT license. No rule of the Semgrep registry, whose license forbids redistribution, was copied or adapted.
- Semgrep runs as a separate, unmodified program from the cache. Its wheel holds no license text; the LGPL-2.1 text is in its repository. Conftest and Gitleaks are Go binaries that contain many other modules; their licenses were not reviewed, and neither binary is redistributed here.
- The lock files under `03-independent-enforcement/integrations/{pre-commit,semgrep}/runtime/` list names, versions and hashes of dependencies, which are not included. Reviewed by declared license only: permissive ones, plus LGPL-2.1-or-later (Semgrep itself). These packages declare theirs without a license expression, in older metadata fields: cfgv, identify, PyYAML, pre_commit, charset-normalizer, exceptiongroup, h11, httpx-sse, markdown-it-py, mcp, mdurl, rich and ruamel.yaml (MIT), distlib (Python-2.0.1), nodeenv, boltons, colorama, glom and semantic-version (BSD), protobuf (BSD-3-Clause), requests (Apache-2.0) and certifi (MPL-2.0). The license files of peewee (MIT text) and face (BSD text) were read, because their metadata names none.
- `03-independent-enforcement/workflow-policies/`, `03-independent-enforcement/evaluation/` and `.github/workflows/` are this project's own work. The workflows use `actions/checkout`, `setup-python`, `setup-node`, `upload-artifact` and `download-artifact` (MIT, GitHub, Inc. and contributors) by commit; GitHub downloads them, and no copy is here.
- The runner's archive holds no license text; the text is in its repository. The archive also contains Node.js and .NET with licenses of their own. Act and Trivy are Go binaries that contain many other modules, whose licenses were not reviewed. Trivy's NOTICE must be kept if it is redistributed. None of the three is redistributed here.
- Trivy's vulnerability database is fetched from `ghcr.io/aquasecurity/trivy-db`. It collects data of many sources with terms of their own, which were not reviewed. It is not redistributed here.
- `03-independent-enforcement/integrations/promptfoo/runtime/package-lock.json` lists names, versions and hashes of dependencies, which are not included. The installed ones were reviewed by declared license only: all permissive.
- `examples/integration-validation/` is this project's own code. It uses the tools' public interfaces and contains none of their files.
- `examples/test-integrity/` is this project's own code. It uses the tools' public interfaces and contains none of their files.
- OpenSpec's telemetry service (PostHog at edge.openspec.dev) has its own terms; UAG runs OpenSpec with telemetry off.

## Templates in the sample projects

Parts of upstream templates are in the samples:

- GSD Core's default `config.json` template, nearly whole, in `examples/gsd-core-demo/.planning/config.json` and `examples/gsd-core-demo/recovery/paused/.planning/config.json`.
- Headings, table headers and fixed sentences of the GSD Core templates in the other files under `examples/gsd-core-demo/`, and of the Spec Kit templates in `examples/spec-kit-demo/specs/`.
- No line of an OpenSpec template was found; its notice is kept because `examples/openspec-demo/` follows its structure.

These notices apply to those parts, each with the permission notice below, which is the same in the three license files:

- GitHub Spec Kit: Copyright GitHub, Inc.
- GSD Core: Copyright (c) 2026 Open GSD
- OpenSpec: Copyright (c) 2025 FISSION AI INC

```text
MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Review for the first preview, 2027-01-01

- The repository distributes this project's own work, under the MIT license in [LICENSE](LICENSE), and the template parts named above. `upstreams.py vendored` found no file that is identical to a file of a pinned upstream. The sample projects that follow upstream templates name them.
- Nobody who clones this repository receives a third-party program with it. `upstreams.py fetch` downloads them from their publishers, and their licenses then apply to you. Read them before you redistribute what was fetched, among them MPL-2.0 and LGPL-2.1 components and GSD Core's proprietary dependency.
- **What is redistributed:** the project's own files, and the template parts named above under the MIT license, which permits redistribution with these notices. The lock files and manifests name dependencies and hold no code of them. Every file outside the evidence, the logs and the lock files was searched for runs of six lines from the files of the pinned packages: apart from the project's own manifests and the standard MIT wording in [LICENSE](LICENSE) and above, only GSD Core's `config.json` matched. A comparison of text does not find rewritten material.
- **Not reviewed:** the license texts of dependencies (only their declarations), the modules inside the Go binaries of Conftest, Gitleaks, Act and Trivy, the operating system packages of the container images, and the sources of Trivy's database.
- This is not legal advice.

If code is ever copied from any project, add its copyright and license text here first.
