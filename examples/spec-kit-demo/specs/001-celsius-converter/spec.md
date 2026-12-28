# Feature Specification: Celsius to Fahrenheit Converter

**Feature Branch**: `001-celsius-converter`

**Created**: 2026-12-27

**Status**: Draft

**Input**: User description: "A small Python library that converts temperatures from Celsius to Fahrenheit. It must reject temperatures below absolute zero (-273.15 °C) with an error, and it must convert a list of Celsius readings in one call while keeping their order. Tests must be written with unittest."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Convert one reading (Priority: P1)

A developer passes one temperature in degrees Celsius and receives the same temperature in
degrees Fahrenheit.

**Why this priority**: it is the core value of the library; nothing else is useful without it.

**Independent Test**: convert known reference points (freezing and boiling point of water, -40)
and compare with their published Fahrenheit values.

**Acceptance Scenarios**:

1. **Given** 0 °C, **When** it is converted, **Then** the result is 32 °F
2. **Given** 100 °C, **When** it is converted, **Then** the result is 212 °F
3. **Given** -40 °C, **When** it is converted, **Then** the result is -40 °F

---

### User Story 2 - Reject impossible readings (Priority: P2)

A developer who passes a temperature below absolute zero gets an error instead of a number.

**Why this priority**: a silently wrong conversion of an impossible input is worse than an error,
but the library is still usable without this check.

**Independent Test**: convert -273.15 °C (accepted) and -273.16 °C (rejected).

**Acceptance Scenarios**:

1. **Given** -273.15 °C, **When** it is converted, **Then** the result is -459.67 °F
2. **Given** -273.16 °C, **When** it is converted, **Then** an error names the rejected value

---

### User Story 3 - Convert many readings at once (Priority: P3)

A developer passes a sequence of Celsius readings and receives the Fahrenheit readings in the same
order.

**Why this priority**: a convenience over converting readings one by one.

**Independent Test**: convert [100, 0, -40] and compare with [212, 32, -40].

**Acceptance Scenarios**:

1. **Given** the readings 100, 0 and -40 °C, **When** they are converted together, **Then** the result is 212, 32 and -40 °F in that order
2. **Given** an empty sequence, **When** it is converted, **Then** the result is empty
3. **Given** a sequence that holds one reading below absolute zero, **When** it is converted, **Then** an error is raised and no partial result is returned

---

### Edge Cases

- Exactly absolute zero (-273.15 °C) is valid; anything lower is rejected.
- An empty sequence converts to an empty result.
- One invalid reading in a sequence rejects the whole call.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The library MUST convert one Celsius reading to Fahrenheit as F = C × 9/5 + 32.
- **FR-002**: The library MUST reject any reading below -273.15 °C with an error that names the rejected value.
- **FR-003**: The library MUST convert a sequence of Celsius readings in one call, returning the Fahrenheit readings in the same order, and MUST reject the whole sequence if any reading is invalid.

### Key Entities

- **Reading**: a temperature value in degrees Celsius (input) or Fahrenheit (output).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All published reference points (0, 100, -40 and -273.15 °C) convert to their published Fahrenheit values within 1e-9.
- **SC-002**: 100% of readings below absolute zero are rejected; none produces a number.
- **SC-003**: A sequence of 3 readings returns 3 results in the input order.

## Assumptions

- Readings are plain numbers; units other than Celsius input and Fahrenheit output are out of scope.
- Results are not rounded; callers round for display.
- Tests use the language's standard unit test framework, as the user asked.
