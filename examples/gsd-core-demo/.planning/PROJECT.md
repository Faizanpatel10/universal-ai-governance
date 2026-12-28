# Todo List

## What This Is

A tiny standard-library Python library that keeps an ordered list of todo items, marks them
done and reports how many are open. It is the GSD Core sample project of Universal AI Governance.

## Core Value

Items are never lost or reordered, and the open/done count is always right.

## Business Context

Demonstration only: shows GSD Core's phase loop, persistent state and session recovery.

## Requirements

### Validated

(None yet: ship to validate)

### Active

- [ ] Add and list items in order (TODO-01)
- [ ] Mark an item done (TODO-02)
- [ ] Summarize open and done items (TODO-03)

### Out of Scope

- Persistence to disk, priorities, due dates: not needed to demonstrate the workflow.

## Context

Python 3.11+, unittest, no third-party packages, no network.

## Constraints

- **Tech stack**: Python standard library only.
- **Testing**: every requirement has a unittest test that names its ID.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Two phases, one plan each | Smallest loop that shows a phase boundary and a resume | Good |
| Subagent roles performed inline | The owner's Phase 1B directive forbids subagents | Good |

---
*Last updated: 2026-12-27 after initialization*
