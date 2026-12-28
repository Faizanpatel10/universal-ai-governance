# Data Model: Celsius to Fahrenheit Converter

## Reading

| Field | Type | Validation |
|---|---|---|
| value (Celsius input) | float or int | MUST be ≥ -273.15, else `ValueError` naming the value (FR-002) |
| value (Fahrenheit output) | float | value × 9/5 + 32 (FR-001) |

A sequence of readings keeps its order through conversion (FR-003). No state, no persistence.
