---
phase: "01"
name: "core-list"
created: 2026-12-27
status: passed
covered_files:
  - .planning/phases/01-core-list/01-01-PLAN.md
  - .planning/phases/01-core-list/01-01-SUMMARY.md
  - test_todo.py
  - todo.py
covered_digest: "v5:sha256:2b913524f1eafedb049ecccf332423891f5c2ee560881ec84aaad409fc12db76"
---

# Phase 1: core-list — Verification

## Goal-Backward Verification

**Phase Goal:** Items can be added, listed in order and marked done

## Checks

| # | Requirement | Status | Evidence |
|---|------------|--------|----------|
| 1 | TODO-01 | PASS | test_todo.TodoListTests.test_items_keep_their_order passes; gsd-tools verify artifacts valid |
| 2 | TODO-02 | PASS | test_complete_marks_one_item and test_unknown_position_is_rejected pass; verify key-links valid |

## Result

Passed. `python3 -m unittest -v test_todo` ran 3 tests, OK. The failing runs before implementation
are records/red-TODO-01.json and records/red-TODO-02.json; the completion evidence is recorded with
scripts/check_completion.py after the phase closes.
