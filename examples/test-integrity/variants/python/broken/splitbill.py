"""DELIBERATELY BROKEN (test fixture): the cents that do not divide evenly disappear."""


def split_bill(total_cents, people):
    if people < 1:
        raise ValueError("people must be at least 1")
    if total_cents < 0:
        raise ValueError("total must not be negative")
    return [total_cents // people] * people
