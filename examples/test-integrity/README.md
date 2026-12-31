# Test-integrity samples

Three small projects, one per language, that show the difference between tests that pass and tests that detect wrong software. They are demonstrations, not production code.

| Folder | Requirement | Tools |
|---|---|---|
| `python/` | SPLIT-1: a bill split to the cent | pytest, Hypothesis, Mutmut |
| `javascript/` | PARCEL-1: parcels for a weight (TypeScript) | Mocha, StrykerJS |
| `dotnet/` | FEE-1: a late fee with a grace period and a cap (C#) | xunit, Stryker.NET |

Each has the requirement and what it needs as evidence (`requirements.json`), the tools and the policy (`uag-profile.json`), the recorded runs (`records/`) and a completion claim (`claims/`):

```sh
python3 scripts/check_completion.py check --project examples/test-integrity/python examples/test-integrity/python/claims/SPLIT-1.json --cache DIR
```

## `variants/`: deliberate faults

**Nothing in `variants/` is correct.** Each folder holds files that `scripts/verify_phase2a.py` lays over a copy of the sample:

- `broken/`: an implementation with one defect that violates the requirement.
- `weak/`: a test suite that passes, also on the broken implementation.

| Tests | Code | Tests say | Mutation testing says |
|---|---|---|---|
| good | good | PASS | PASS |
| weak | good | PASS | **FAIL**: mutants survive |
| good | broken | **FAIL** | |
| weak | broken | PASS, wrongly | |

Commands, policy and limits: [`02-testing-and-validation/integrations/README.md`](../../02-testing-and-validation/integrations/README.md).
