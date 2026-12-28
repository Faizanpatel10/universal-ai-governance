"""Greeting helper. This is the existing project that the OpenSpec change modifies."""


def greet(name):
    # OpenSpec change handle-blank-names: "Greeting by name" and "Blank name fallback".
    name = name.strip()
    return f"Hello, {name or 'friend'}!"
