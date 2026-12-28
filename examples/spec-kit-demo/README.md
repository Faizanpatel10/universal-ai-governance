# Spec Kit demo

A deliberately small, isolated sample: a Celsius to Fahrenheit converter built from start to
finish with GitHub Spec Kit 1.5.1 (GOV-02). It is a demonstration, not production code.

| Path | Spec Kit step |
|---|---|
| `.specify/memory/constitution.md` | `/speckit-constitution`: five principles, version 1.0.0 |
| `specs/001-celsius-converter/spec.md`, `checklists/requirements.md` | `/speckit-specify`: user stories, FR-001 to FR-003, success criteria, quality checklist |
| `plan.md`, `research.md`, `data-model.md`, `contracts/api.md`, `quickstart.md` | `/speckit-plan` |
| `tasks.md` | `/speckit-tasks`; every task names its requirement, and all are done |
| `tempconv.py`, `test_tempconv.py` | `/speckit-implement`, test first; `/speckit-converge` found nothing left |
| `.specify/feature.json` | the active feature (Spec Kit's own `.gitignore` excludes it; it is kept here for the verifier) |
| `uag-profile.json` | selects Spec Kit as the only specification workflow |
| `requirements.json`, `records/`, `claims/` | UAG: required tests, a failing run then a passing run per requirement, and the claims |

The scaffold that `specify init` writes (scripts, templates, agent skills) is not committed;
`scripts/verify_phase1b.py` regenerates it in throwaway copies. The prompt steps were carried out
once by the implementing agent; the verifier re-checks their results with Spec Kit's own
`check-prerequisites.sh` gate and with UAG's checks:

```sh
python3 scripts/spec_trace.py check --project examples/spec-kit-demo        # TRACED
python3 scripts/workflow_profile.py check --project examples/spec-kit-demo  # VALID
python3 scripts/check_completion.py check --project examples/spec-kit-demo \
    examples/spec-kit-demo/claims/FR-001.json                               # ACCEPTED
```

Changing any file here other than `records/` and `claims/` makes the evidence stale until the
passing runs are recorded again.

## License

The constitution, specification, checklist, plan and tasks follow the structure of Spec Kit's
templates, MIT License, "Copyright GitHub, Inc.", rewritten for this sample.
