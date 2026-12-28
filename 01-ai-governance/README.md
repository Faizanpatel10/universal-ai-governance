# Group 01: AI governance

How an agent plans, records decisions, grounds itself in real documentation and resumes work. Integration is Phase 1.

**Status:** all six are `INTEGRATED`: GOV-01, GOV-03 and GOV-05 in Phase 1A, GOV-02, GOV-04 and GOV-06 in Phase 1B; see `integrations/`. None has the final verified status: Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`, and that status is a separate owner decision. The `../governance/upstream-registry.json` file is the source of truth for status and risk notes, and Phase 0 verification fails if this table differs from it.

| ID | Upstream | Intended capability | License | Status |
|---|---|---|---|---|
| GOV-01 | [Superpowers](https://github.com/obra/superpowers) | TDD, verification before completion, systematic debugging, planning, requirements compliance, code review | MIT | INTEGRATED |
| GOV-02 | [GitHub Spec Kit](https://github.com/github/spec-kit) | Specification-driven development, project constitutions, requirements and acceptance criteria, traceability | MIT | INTEGRATED |
| GOV-03 | [Context7](https://github.com/upstash/context7) | Version-specific library documentation over MCP to reduce invented API usage | MIT | INTEGRATED |
| GOV-04 | [GSD Core](https://github.com/open-gsd/gsd-core) | Persistent project context, phase-based implementation, fresh-session recovery, gap detection | MIT | INTEGRATED |
| GOV-05 | [AGENTS.md](https://github.com/agentsmd/agents.md) | Persistent repository instructions readable by several coding agents | MIT | INTEGRATED |
| GOV-06 | [OpenSpec](https://github.com/Fission-AI/OpenSpec) | Structured change proposals for existing projects, specification management, change tracking | MIT | INTEGRATED |

## To investigate in Phase 1

Answered for all six in each one's `integrations/` README and registry assessment.

| ID | Questions |
|---|---|
| GOV-01 | Which verification, debugging and review workflows can be adopted without conflicting with the rules in `governance/RULES.md`? |
| GOV-02 | Constitutions, requirement traceability and implementation verification: what is enforced by tooling and what is prompt text only? |
| GOV-03 | How is documentation pinned to a library version? What leaves the machine, under which terms and limits? |
| GOV-04 | Context management, phase tracking and recovery. Which exact version to pin? |
| GOV-05 | Which agents read the file, and how does instruction precedence differ between them? |
| GOV-06 | Change proposals on an existing codebase, and how implementation is tracked against them. |

## Workflow selection

GOV-02, GOV-04 and GOV-06 are alternatives. A project's `uag-profile.json` selects **at most one** of them, and `scripts/workflow_profile.py` rejects more. Which tool owns each step, including where Superpowers and GSD Core overlap, is in [the architecture notes](../docs/ARCHITECTURE.md#workflow-selection).
