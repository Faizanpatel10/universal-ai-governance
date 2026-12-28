# GSD Core demo

A deliberately small, isolated sample: an ordered todo list built in two phases with GSD Core
1.26.0 (GOV-04), with the session paused in the middle of phase 2 and resumed from the saved
files. It is a demonstration, not production code.

| Path | GSD step |
|---|---|
| `.planning/PROJECT.md`, `REQUIREMENTS.md`, `ROADMAP.md`, `STATE.md`, `config.json` | `/gsd-new-project`: TODO-01 to TODO-03 in two phases |
| `.planning/phases/01-core-list/` | phase 1: plan, test-first execution, summary, verification, `phase complete` |
| `.planning/phases/02-reporting/` | phase 2: planned, task 1 done, **paused**, resumed, task 2 done, verified, `phase complete` |
| `recovery/paused/` | the whole project exactly as it was at the pause: `HANDOFF.json`, `.continue-here.md` and the session recorded in `STATE.md` |
| `todo.py`, `report.py`, `test_todo.py`, `test_report.py` | the code and tests; each test names its requirement |
| `uag-profile.json` | selects GSD Core as the only specification workflow |
| `requirements.json`, `records/`, `claims/` | UAG: required tests, a failing run then a passing run per requirement, and the claims |

`config.json` turns off `planning.commit_docs` and `git.create_tag`, because commits need the
owner's approval; the summaries say "Task Commits: None". The GSD agent roles were performed
inline by the implementing agent, because the owner's directive forbids subagents; every state
change went through `gsd-tools`.

What `scripts/verify_phase1b.py` re-checks: the gates of `gsd-tools` on a copy with GSD Core
installed locally (`gsd_core_workflow`), and, from a copy of `recovery/paused/` alone, that GSD
Core reports where the session stopped, what is next and what is missing, and that the
continuation completes the phase (`gsd_core_recovery`).

```sh
python3 scripts/spec_trace.py check --project examples/gsd-core-demo        # TRACED
python3 scripts/workflow_profile.py ownership --project examples/gsd-core-demo
```

## License

The planning files follow the structure of GSD Core's templates, MIT License, "Copyright (c) 2026
Open GSD", rewritten for this sample.
