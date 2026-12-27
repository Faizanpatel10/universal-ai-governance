# Verification demo

A deliberately small, isolated example of the completion-claim gate
(`scripts/check_completion.py`). It is a demonstration, not production code.

| File | Role |
|---|---|
| `requirements.json` | The approved requirement and the tests that must pass for it |
| `test_slug.py` | Tests, written first |
| `slug.py` | The implementation |
| `records/` | Evidence written by `check_completion.py run`: a failing run before the implementation, then a passing run |
| `claims/DEMO-1.json` | The completion claim that the gate checks |

How it was produced, from the repository root:

```sh
python3 scripts/check_completion.py run --project examples/verification-demo \
    --requirement DEMO-1 --out red-DEMO-1 -- python3 -m unittest -v test_slug   # before slug.py worked: exit 1
python3 scripts/check_completion.py run --project examples/verification-demo \
    --requirement DEMO-1 --out green-DEMO-1 -- python3 -m unittest -v test_slug # after: exit 0
python3 scripts/check_completion.py check --project examples/verification-demo \
    examples/verification-demo/claims/DEMO-1.json                               # ACCEPTED
```

Changing any file here other than `records/` and `claims/` makes the evidence stale and the
claim is rejected until the passing run is recorded again. The negative cases (missing evidence,
failed command, contradictory results, unexecuted or skipped tests, stale evidence, unsupported
claims) are exercised on throwaway copies by `tests/test_completion_gate.py` and by
`scripts/verify_phase1a.py`.
