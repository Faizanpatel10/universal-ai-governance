# Examples

## From a requirement to an accepted claim

A whole run in a new project, on Linux x86-64 with CPython 3.14. The output was taken from a run on 2027-01-02, that of `fetch` from one on 2027-01-01; local paths are replaced and long lists shortened.

The project has one function and three tests:

```python
# splitbill.py
def split(total_cents: int, people: int) -> list[int]:
    """Shares that add up to the bill and differ by at most one cent."""
    if people < 1 or total_cents < 0:
        raise ValueError("a bill needs someone to pay it and cannot be negative")
    share, rest = divmod(total_cents, people)
    return [share + 1] * rest + [share] * (people - rest)
```

```python
# tests/test_splitbill.py
import pytest

from splitbill import split


def test_ten_euros_between_three():  # SPLIT-1
    assert split(1000, 3) == [334, 333, 333]


def test_the_shares_add_up():  # SPLIT-1
    assert sum(split(12345, 7)) == 12345


def test_a_bill_needs_someone_to_pay_it():  # SPLIT-1
    with pytest.raises(ValueError):
        split(100, 0)
```

A `pyproject.toml` with `pythonpath = ["."]` for pytest, and everything committed.

### 1. Set it up

```console
$ python3 -I -S ~/universal-ai-governance/scripts/uag.py detect
Kind of project:   Python package (pyproject.toml)
Test languages detected: python
Static analysis:   Python
...
Component candidate .: Python package (pyproject.toml)

Rules and agent files fit every project. Optional checks for this one: --checks testing,enforcement
Choose 'testing' only if the tests run with pytest, Mocha or 'dotnet test'; no other test runner is supported.
These are candidate checks, not confirmed runners. Check the configuration and actual results before relying on them.

$ python3 -I -S ~/universal-ai-governance/scripts/uag.py install --checks testing,enforcement --write
create AGENTS.md
create CLAUDE.md
...
create uag-profile.json: testing, enforcement
create governance/uag.py
DONE. 'rollback' undoes it as long as these files stay as they are.
```

Without `--write` the same command only prints the plan. Commit the new files.

### 2. Get the tools

Before that, nothing passes, and nothing pretends to:

```console
$ python3 -I -S governance/uag.py verify
PASS           setup: complete, current and valid
BLOCKED        tests python
    BLOCKED tests
      E_TOOL_UNAVAILABLE: TEST-10 is unavailable: MISSING: not fetched (run upstreams.py fetch)
...
Scope: ALL_SELECTED; a successful result is limited to the checks that ran.
Project-check coverage: BLOCKED
BLOCKED: 0 of 2 selected checks passed

$ python3 -I -S governance/uag.py fetch
...
VERIFIED ENF-17 Conftest 0.71.1 at 8f7ac015cb51 (2 pinned files)
VERIFIED ENF-18 Semgrep 1.190.0 at 59a2f3607a3f (7 pinned files)
VERIFIED ENF-19 Gitleaks 8.30.1 at 83d9cd684c87 (2 pinned files)
VERIFIED TEST-10 Hypothesis 6.179.0 at fc3219318476 (5 pinned files)

$ python3 -I -S governance/uag.py verify
PASS           setup: complete, current and valid
PASS           tests python
PASS           enforcement
Scope: ALL_SELECTED; a successful result is limited to the checks that ran.
Project-check coverage: PASS
PASS: 2 of 2 selected checks passed
```

### 3. State the requirement and record the evidence

`requirements.json`, written by a person, says what must pass:

```json
{"requirements": {"SPLIT-1": {
  "text": "A bill is split into one share per person. The shares add up to the bill. Fewer than one person is refused.",
  "required_tests": ["tests.test_splitbill::test_ten_euros_between_three",
                     "tests.test_splitbill::test_the_shares_add_up",
                     "tests.test_splitbill::test_a_bill_needs_someone_to_pay_it"]}}}
```

The test run and, because the profile has an `enforcement` section, the enforcement checks are recorded:

```console
$ python3 -I -S governance/uag.py run check_completion run --requirement SPLIT-1 --out tests-SPLIT-1 \
    --results pytest-junit:records/tests-SPLIT-1.xml -- \
    python3 -I -S governance/uag.py run test_integrity tests --report records/tests-SPLIT-1.xml
recorded records/tests-SPLIT-1.json: exit 0, 3 tests reported

$ python3 -I -S governance/uag.py run check_completion run --requirement SPLIT-1 --out enforcement \
    --results enforcement:records/enforcement.report.json -- \
    python3 -I -S governance/uag.py run enforce run --report records/enforcement.report.json
recorded records/enforcement.json: exit 0, enforcement report kept
```

### 4. Claim, and have the claim checked

`claims/SPLIT-1.json`, which an agent writes when it says it is done:

```json
{"requirement": "SPLIT-1", "status": "complete", "statement": "Bills are split to the cent.",
 "evidence": ["records/tests-SPLIT-1.json", "records/enforcement.json"],
 "tests": {"ran": 3, "passed": 3, "failed": 0, "skipped": 0}}
```

```console
$ python3 -I -S governance/uag.py run check_completion check claims/SPLIT-1.json
ACCEPTED SPLIT-1: Bills are split to the cent.
  run again now with the same result: records/tests-SPLIT-1.json
  run again now with the same result: records/enforcement.json
```

### 5. Break it

The implementation is changed to give everybody the same share. The claim and its records stay as they were:

```console
$ python3 -I -S governance/uag.py run check_completion check claims/SPLIT-1.json
REJECTED SPLIT-1: Bills are split to the cent.
  E_STALE: records/tests-SPLIT-1.json: project files changed after it was recorded
  E_STALE: records/enforcement.json: project files changed after it was recorded
```

### 6. Stop a bad commit, if you want the hook

After fetching pre-commit and installing the hook ([how](GETTING_STARTED.md#configure)), committing a call that runs a shell is refused:

```console
$ git commit -m "a risky call"
Universal AI Governance: enforcement checks..............................Failed
- hook id: uag-enforcement
- exit code: 1

FAIL enforcement: static=FAIL, ...
  E_FINDING: risky.py:5 python-command: A shell runs this command. Pass a list of arguments and leave shell off.
```

`git commit --no-verify` passes it by. It is early feedback, not enforcement.

### 7. Remove it

```console
$ python3 -I -S governance/uag.py uninstall --write
REFUSED
  E_HOOK: the commit hook is installed; remove it first: python3 -I -S governance/uag.py run local_hook remove

$ python3 -I -S governance/uag.py run local_hook remove
REMOVED.

$ python3 -I -S governance/uag.py uninstall --write
remove .agents/rules/uag-governance.md
remove AGENTS.md
...
KEPT records/: evidence and claims are the project's own
KEPT claims/: evidence and claims are the project's own
DONE. 'rollback' undoes it as long as these files stay as they are.
```

Compared with the project before step 1, only `claims/`, `records/` and `requirements.json` remain, which are yours, and the copy for `rollback` inside `.git/`.

## Sample projects

Small projects in [`examples/`](../examples/), with their claims and records. Run these from the framework's top directory, with the tools fetched into `DIR`. They need what their tool needs: Docker for `service`, and the pinned browser for `web`.

```sh
python3 -I -S scripts/check_completion.py check --project examples/verification-demo examples/verification-demo/claims/DEMO-1.json
python3 -I -S scripts/check_completion.py check --project examples/test-integrity/python examples/test-integrity/python/claims/SPLIT-1.json --cache DIR
python3 -I -S scripts/spec_trace.py check --project examples/spec-kit-demo --cache DIR
```

| Sample | Shows | Claim or check |
|---|---|---|
| [`verification-demo`](../examples/verification-demo/README.md) | the gate alone, with a recorded failing run first | `claims/DEMO-1.json` |
| [`test-integrity/python`](../examples/test-integrity/python/) | pytest, Mutmut, Hypothesis | `claims/SPLIT-1.json` |
| [`test-integrity/javascript`](../examples/test-integrity/javascript/) | Mocha, StrykerJS, two reviewed timeouts | `claims/PARCEL-1.json` |
| [`test-integrity/dotnet`](../examples/test-integrity/dotnet/) | `dotnet test`, Stryker.NET | `claims/FEE-1.json` |
| [`integration-validation/api`](../examples/integration-validation/api/) | Schemathesis against a local API | `claims/QUOTE-1.json` |
| [`integration-validation/web`](../examples/integration-validation/web/) | Playwright | `claims/SEATS-1.json` |
| [`integration-validation/service`](../examples/integration-validation/service/) | Testcontainers with PostgreSQL | `claims/STOCK-1.json` |
| [`local-enforcement/project`](../examples/local-enforcement/project/) | Semgrep, Gitleaks, Conftest | `claims/NOTE-1.json` |
| [`spec-kit-demo`](../examples/spec-kit-demo/) | GitHub Spec Kit from constitution to converge | `spec_trace.py check` |
| [`gsd-core-demo`](../examples/gsd-core-demo/) | GSD Core, with a pause and a resume | `spec_trace.py check` |
| [`openspec-demo`](../examples/openspec-demo/) | a change to an existing module with OpenSpec | `spec_trace.py check` |
