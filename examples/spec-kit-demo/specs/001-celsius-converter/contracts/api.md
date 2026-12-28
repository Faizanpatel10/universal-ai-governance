# Contract: tempconv module

| Function | Input | Output | Errors |
|---|---|---|---|
| `to_fahrenheit(celsius)` | one number in °C | float in °F | `ValueError` if celsius < -273.15; the message contains the value |
| `convert_all(readings)` | iterable of numbers in °C | list of floats in °F, same order | `ValueError` if any reading < -273.15; nothing is returned |
