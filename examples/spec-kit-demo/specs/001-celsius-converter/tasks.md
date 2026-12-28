# Tasks: Celsius to Fahrenheit Converter

**Input**: Design documents from `specs/001-celsius-converter/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/api.md, quickstart.md

**Tests**: requested. The constitution (principle I) requires a failing unittest test for each
functional requirement before its implementation. Each task names the requirement it serves.

**Organization**: tasks are grouped by user story so that each story can be implemented and tested independently.

## Phase 1: Setup

- [x] T001 Create empty module tempconv.py and test module test_tempconv.py at the project root

## Phase 2: Foundational

No foundational tasks: the stories share nothing beyond the module created in T001.

## Phase 3: User Story 1 - Convert one reading (Priority: P1) MVP

**Goal**: convert one Celsius reading to Fahrenheit.

**Independent Test**: `python3 -m unittest -v test_tempconv.ToFahrenheitTests`

- [x] T002 [US1] Write failing tests for FR-001 (0, 100 and -40 °C) in test_tempconv.py
- [x] T003 [US1] Implement to_fahrenheit for FR-001 in tempconv.py

## Phase 4: User Story 2 - Reject impossible readings (Priority: P2)

**Goal**: reject readings below absolute zero.

**Independent Test**: `python3 -m unittest -v test_tempconv.AbsoluteZeroTests`

- [x] T004 [US2] Write failing tests for FR-002 (-273.15 accepted, -273.16 rejected, message names the value) in test_tempconv.py
- [x] T005 [US2] Add the absolute zero check for FR-002 to to_fahrenheit in tempconv.py

## Phase 5: User Story 3 - Convert many readings at once (Priority: P3)

**Goal**: convert a sequence in order, rejecting it whole if any reading is invalid.

**Independent Test**: `python3 -m unittest -v test_tempconv.ConvertAllTests`

- [x] T006 [US3] Write failing tests for FR-003 (order kept, empty sequence, invalid reading rejects all) in test_tempconv.py
- [x] T007 [US3] Implement convert_all for FR-003 in tempconv.py

## Phase 6: Polish & Cross-Cutting Concerns

- [x] T008 Run the quickstart.md validation commands for FR-001, FR-002 and FR-003

## Dependencies & Execution Order

- T001 before everything. Within each story the test task precedes its implementation task.
- US2 extends the function written in US1, so T005 follows T003. US3 uses to_fahrenheit, so T007 follows T005.
- T008 last.

## Parallel Opportunities

None worth taking: every task edits one of the same two files.

## Implementation Strategy

MVP is User Story 1 (T001 to T003). Then US2 and US3 in priority order, each verified by its own test class.
