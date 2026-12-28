"""Celsius to Fahrenheit conversion (Spec Kit demo, specs/001-celsius-converter)."""

ABSOLUTE_ZERO_C = -273.15


def to_fahrenheit(celsius):
    """FR-001 and FR-002: one reading in degrees Celsius, returned in degrees Fahrenheit."""
    if celsius < ABSOLUTE_ZERO_C:
        raise ValueError(f"{celsius} °C is below absolute zero ({ABSOLUTE_ZERO_C} °C)")
    return celsius * 9 / 5 + 32


def convert_all(readings):
    """FR-003: every reading is checked before any is converted, so no partial result escapes."""
    readings = list(readings)
    for celsius in readings:
        if celsius < ABSOLUTE_ZERO_C:
            raise ValueError(f"{celsius} °C is below absolute zero ({ABSOLUTE_ZERO_C} °C)")
    return [to_fahrenheit(celsius) for celsius in readings]
