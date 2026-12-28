# Baseline

`greet.py` and `test_greet.py` exactly as they were before the OpenSpec change
`handle-blank-names`. The verifier runs the baseline's own test to show the existing behaviour,
then runs the change's tests against the baseline `greet.py` to show they fail there.
