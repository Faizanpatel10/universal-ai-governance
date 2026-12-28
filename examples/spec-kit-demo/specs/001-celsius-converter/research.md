# Research: Celsius to Fahrenheit Converter

No NEEDS CLARIFICATION items remained in the Technical Context.

## Conversion formula

- Decision: F = C × 9/5 + 32, computed in floating point without rounding.
- Rationale: the exact linear relation between the scales; the spec leaves rounding to callers.
- Alternatives considered: rounding to one decimal (rejected: loses precision the caller may need).

## Absolute zero bound

- Decision: reject when C < -273.15; accept exactly -273.15.
- Rationale: -273.15 °C is absolute zero by definition of the Celsius scale.
- Alternatives considered: clamping to -273.15 (rejected: constitution principle IV forbids silent substitution).

## Sequence handling

- Decision: validate every reading first, then convert, so an invalid reading leaves no partial result.
- Rationale: FR-003 requires rejecting the whole sequence.
- Alternatives considered: skipping invalid readings (rejected: hides bad data).
