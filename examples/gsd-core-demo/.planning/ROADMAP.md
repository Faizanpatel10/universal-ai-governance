# Roadmap: Todo List

## Overview

Phase 1 builds the list itself; phase 2 adds a report on top of it.

## Phases

- [x] **Phase 1: Core list** - add, list and complete items (completed 2026-12-27)
- [x] **Phase 2: Reporting** - summary of open and done items (completed 2026-12-27)

## Phase Details

### Phase 1: Core list
**Goal**: Items can be added, listed in order and marked done
**Depends on**: Nothing (first phase)
**Requirements**: TODO-01, TODO-02
**Success Criteria** (what must be TRUE):
  1. Items come back in the order they were added
  2. Marking a valid position done changes only that item; an invalid position raises IndexError
**Plans**: 1/1 plans complete

Plans:
- [x] 01-01: TodoList class with add, items and complete

### Phase 2: Reporting
**Goal**: A one-line summary of the list
**Depends on**: Phase 1
**Requirements**: TODO-03
**Success Criteria** (what must be TRUE):
  1. summary() returns "N open, M done" for any list
**Plans**: 1/1 plans complete

Plans:
- [x] 02-01: summary function in report.py

## Progress

**Execution Order:**
Phases execute in numeric order: 1 → 2

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Core list | 1/1 | Complete    | 2026-12-27 |
| 2. Reporting | 1/1 | Complete    | 2026-12-27 |
