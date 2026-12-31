# Group 03: Independent enforcement

Checks that run without relying on an agent's own report. ENF-14 and ENF-17 to ENF-19 were integrated in Phase 3A as local checks, the other four in Phase 3B, with [workflows for CI](ci/README.md). **Nothing is enforced independently today**: GitHub runs the workflows, but [branch protection](ci/branch-protection.md) is optional and not active, so they block no merge.

**Status:** all eight entries are `INTEGRATED`; see [`integrations/`](integrations/README.md). None has the final verified status, which is a separate owner decision. The `../governance/upstream-registry.json` file is the source of truth for status and risk notes, and Phase 0 verification fails if this table differs from it.

| ID | Upstream | Intended capability | License | Status |
|---|---|---|---|---|
| ENF-14 | [Pre-commit](https://github.com/pre-commit/pre-commit) | Automated local quality and security checks before commit | MIT | INTEGRATED |
| ENF-15 | [GitHub Actions Runner](https://github.com/actions/runner) | CI/CD execution independent of the implementing agent | MIT | INTEGRATED |
| ENF-16 | [Act](https://github.com/nektos/act) | Local execution of supported GitHub Actions workflows | MIT | INTEGRATED |
| ENF-17 | [Conftest](https://github.com/open-policy-agent/conftest) | Machine-enforced configuration and governance policies (Rego) | Apache-2.0 | INTEGRATED |
| ENF-18 | [Semgrep](https://github.com/semgrep/semgrep) | Static analysis and security-pattern detection | LGPL-2.1 | INTEGRATED |
| ENF-19 | [Gitleaks](https://github.com/gitleaks/gitleaks) | Secret and credential detection | MIT | INTEGRATED |
| ENF-20 | [Trivy](https://github.com/aquasecurity/trivy) | Vulnerability, dependency and configuration scanning | Apache-2.0 | INTEGRATED |
| ENF-21 | [Promptfoo](https://github.com/promptfoo/promptfoo) | Evaluation and security testing of AI applications, prompts and agents; not a general hallucination detector | MIT | INTEGRATED |

## Constraints that stay in force

- This repository is public. Do not attach a self-hosted runner (ENF-15) to it.
- Pin third-party GitHub Actions by commit SHA, not by tag (see the ENF-20 risk note).
- Use Act (ENF-16) 0.2.99 or later, and do not treat local runs as independent evidence.
- Write original Semgrep rules; do not copy registry rules into this repository (ENF-18). The rules in `rules/` are original.
- Promptfoo (ENF-21) evaluates AI applications. It does not detect every hallucination or false completion claim.
