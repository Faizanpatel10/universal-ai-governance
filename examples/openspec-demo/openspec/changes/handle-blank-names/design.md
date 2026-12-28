# Design

## Context

`greet(name)` in `greet.py` formats the name as received. It has one existing test
(`ExistingGreetingTests.test_greets_by_name`) that must keep passing. See proposal.md - Why.

## Goals / Non-Goals

**Goals:**
- Normalize the name inside `greet` so every caller benefits without changing call sites.

**Non-Goals:**
- Internal whitespace ("Ada  Lovelace" stays as given), case changes, other languages.

## Decisions

- Strip with `str.strip()` before formatting. Alternative: rejecting padded names with an error;
  rejected because callers pass raw user input and would all need new error handling.
- Use the fallback word "friend" when the stripped name is empty. Alternative: raising
  `ValueError`; rejected because a greeting should never fail for display purposes.

## Risks / Trade-offs

- [A caller relied on padding being kept] → no such caller exists in this project; the proposal
  states the behaviour change.
