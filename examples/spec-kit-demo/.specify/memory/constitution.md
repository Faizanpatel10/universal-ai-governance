# Temperature Converter Constitution

## Core Principles

### I. Test-First (NON-NEGOTIABLE)

Every functional requirement MUST have at least one unittest test that names the requirement
identifier. The test MUST be seen failing before the code that makes it pass is written.

Rationale: a requirement without a failing-then-passing test cannot be shown to be met.

### II. Traceable Requirements

Every functional requirement MUST be referenced by at least one task in `tasks.md`, and a
completion claim for it MUST be accepted by the Universal AI Governance completion gate
(`scripts/check_completion.py`) before the feature is called complete.

Rationale: the chain requirement → task → test → evidence makes unsupported claims visible.

### III. Standard Library Only

The code MUST use only the Python standard library and MUST NOT use the network.

Rationale: the example has to run offline and without installing anything.

### IV. Explicit Errors

Invalid input MUST raise `ValueError` with a message that names the rejected value. Silent
clamping or substitution of a default is forbidden.

Rationale: a wrong temperature that looks valid is worse than an error.

### V. Simplicity

One module, one public function per requirement group, no configuration. New principles are added
only when a requirement needs them.

Rationale: this is a demonstration project; anything beyond the requirements is noise.

## Constraints

Python 3.11 or later. Tests run with `python3 -m unittest -v test_tempconv` from the project root.

## Development Workflow

Specification, plan and tasks are produced with GitHub Spec Kit 1.5.1. Implementation follows
`tasks.md` in order. Completion evidence is recorded with `scripts/check_completion.py run` and
the claim is checked with `scripts/check_completion.py check`.

## Governance

This constitution supersedes other practices for this project. An amendment needs a written
reason, a version bump (MAJOR for removed or redefined principles, MINOR for added principles,
PATCH for wording) and a check that `spec.md`, `plan.md` and `tasks.md` still comply.

**Version**: 1.0.0 | **Ratified**: 2026-12-27 | **Last Amended**: 2026-12-27
