"""Split a bill between people without losing or inventing a cent."""


def split_bill(total_cents, people):
    """Return one share per person, largest first. See requirements.json, SPLIT-1."""
    if people < 1:
        raise ValueError("people must be at least 1")
    if total_cents < 0:
        raise ValueError("total must not be negative")
    base, extra = divmod(total_cents, people)
    return [base + 1] * extra + [base] * (people - extra)
