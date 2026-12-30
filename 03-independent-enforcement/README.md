# Group 03: Independent enforcement

Checks that run without relying on an agent's own report. ENF-14 and ENF-17 to ENF-19 were integrated in Phase 3A as local checks. **Nothing is enforced independently today**: whoever can write to a repository can skip a local check. CI and branch protection are Phase 3B, which is not authorized.

**Status:** four entries are `INTEGRATED`; see [`integrations/`](integrations/README.md). None has the final verified status, which is a separate owner decision. The other four are `INVENTORIED`: listed and identified only. The `../governance/upstream-registry.json` file is the source of truth for status and risk notes, and Phase 0 verification fails if this table differs from it.

| ID | Upstream | Intended capability | License | Status |
|---|---|---|---|---|
| ENF-14 | [Pre-commit](https://github.com/pre-commit/pre-commit) | Automated local quality and security checks before commit | MIT | INTEGRATED |
| ENF-15 | [GitHub Actions Runner](https://github.com/actions/runner) | CI/CD execution independent of the implementing agent | MIT | INVENTORIED |
| ENF-16 | [Act](https://github.com/nektos/act) | Local execution of supported GitHub Actions workflows | MIT | INVENTORIED |
| ENF-17 | [Conftest](https://github.com/open-policy-agent/conftest) | Machine-enforced configuration and governance policies (Rego) | Apache-2.0 | INTEGRATED |
| ENF-18 | [Semgrep](https://github.com/semgrep/semgrep) | Static analysis and security-pattern detection | LGPL-2.1 | INTEGRATED |
| ENF-19 | [Gitleaks](https://github.com/gitleaks/gitleaks) | Secret and credential detection | MIT | INTEGRATED |
| ENF-20 | [Trivy](https://github.com/aquasecurity/trivy) | Vulnerability, dependency and configuration scanning | Apache-2.0 | INVENTORIED |
| ENF-21 | [Promptfoo](https://github.com/promptfoo/promptfoo) | Evaluation and security testing of AI applications, prompts and agents; not a general hallucination detector | MIT | INVENTORIED |

## Constraints to respect before integrating

- This repository is public. Do not attach a self-hosted runner (ENF-15) to it.
- Pin third-party GitHub Actions by commit SHA, not by tag (see the ENF-20 risk note).
- Require Act (ENF-16) 0.2.99 or later, and do not treat local runs as independent evidence.
- Write original Semgrep rules; do not copy registry rules into this repository (ENF-18). The rules in `rules/` are original.
- Promptfoo (ENF-21) evaluates AI applications. It does not detect every hallucination or false completion claim.
