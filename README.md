# universal-ai-governance
Universal AI development, verification, governance and quality assurance framework.

## Status

**Early stage.** This repository holds governance rules, an inventory of 21 upstream projects and checks for that inventory. All of them are integrated, each at a pinned version: the six for AI governance, Stryker.NET, Mutmut, StrykerJS and Hypothesis for test integrity, Playwright, Testcontainers for .NET and Schemathesis for testing running applications, pre-commit, Conftest, Semgrep and Gitleaks for local checks, and the GitHub Actions Runner, Act, Trivy and Promptfoo for CI, dependencies and agents' statements. None is marked verified. You can [set up your own project](docs/GETTING_STARTED.md) with them; this has been tried on small samples only. **The workflows for CI run on GitHub, but no branch protection is active**, so nothing here enforces rules in your project independently of you and your agent. [Project state](docs/PROJECT_STATE.md) says what is done and what is not.

No framework can guarantee zero hallucinations or perfect software.

## Layout

| Path | Contents |
|---|---|
| [`01-ai-governance/`](01-ai-governance/README.md) | 6 upstreams: specification, context, documentation grounding |
| [`02-testing-and-validation/`](02-testing-and-validation/README.md) | 7 upstreams: mutation, property, browser, integration and API testing |
| [`03-independent-enforcement/`](03-independent-enforcement/README.md) | 8 upstreams: hooks, CI, policy, scanning, evaluation |
| [`governance/`](governance/RULES.md) | Canonical rules and the machine-readable registry |
| [`verification/`](verification/README.md) | Acceptance criteria and evidence |
| [`examples/`](examples/verification-demo/README.md) | Small demonstrations of the completion-claim check, the specification workflows, [test integrity and running applications](02-testing-and-validation/integrations/README.md), and [local enforcement](03-independent-enforcement/integrations/README.md) |
| [`.github/workflows/`](03-independent-enforcement/ci/README.md) | The workflows for CI, and how they decide |
| [`docs/`](docs/ARCHITECTURE.md) | Architecture, [roadmap](docs/ROADMAP.md) and [project state](docs/PROJECT_STATE.md) |

## Verify

To use the framework in a project of yours, follow [Using the framework in your project](docs/GETTING_STARTED.md). The commands below check this repository itself.

Uses the Python standard library and Git. Fetching and verifying the upstreams also needs Node.js, Claude Code, a local Docker daemon and the network. **Verified only on Linux x86-64 with the Python version named in the evidence record.** Other Python versions, macOS and Windows are unverified. Use a full clone, because the checks read the baseline commit.

```sh
python3 -I -S scripts/validate_inventory.py
python3 -m unittest discover -s tests
python3 -I -S scripts/fault_inject.py
python3 -I -S scripts/secure_start.py verify_phase4 --check
```

The last command reports whether the stored evidence still applies to the files you have, before or after a commit, and lists every criterion that has not passed. See [verification](verification/README.md) for how that works and what it does not prove.

## License

Original code is MIT licensed; see [LICENSE](LICENSE). Referenced upstream projects keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
