# Proposal

## Why

`greet` puts whatever it receives between "Hello, " and "!", so a blank or padded name gives
"Hello, !" or "Hello,    Ada  !". Callers pass user input straight through, so this shows up in
real output.

## What Changes

- Names are greeted with surrounding whitespace removed.
- A blank or whitespace-only name is greeted as "friend".
- The greeting format for an ordinary name ("Hello, Ada!") does not change.

## Capabilities

### New Capabilities
- `greeting`: how the project greets a person by name, including names that are blank or padded.

### Modified Capabilities

None: the project had no specs before this change.

## Impact

`greet.py` (the `greet` function) and its tests in `test_greet.py`. No new dependencies; the
public signature `greet(name)` is unchanged.
