# OpenSpec demo

A deliberately small, isolated sample of an OpenSpec 2.4.2 (GOV-06) change to an existing
project. It is a demonstration, not production code.

The existing project was `greet.py` with one test; both are kept unchanged in `baseline/`. It
returned `"Hello, !"` for a blank name and kept padding. The change `handle-blank-names` fixes
that:

| Path | OpenSpec step |
|---|---|
| `openspec/config.yaml` | `openspec init --tools claude --scope project` |
| `openspec/changes/handle-blank-names/proposal.md` | why and what changes; new capability `greeting` |
| `.../specs/greeting/spec.md` | spec delta: requirements "Greeting by name" and "Blank name fallback", each with scenarios |
| `.../design.md`, `.../tasks.md` | design decisions, and tasks that each name their requirement; all done |
| `greet.py`, `test_greet.py` | the change, test first; the existing test still passes |
| `uag-profile.json` | selects OpenSpec as the only specification workflow |
| `requirements.json`, `records/`, `claims/` | UAG: required tests, a failing run on the old code then a passing run, and the claims |

The change is left open here. `scripts/verify_phase1b.py` validates it strictly, archives it on a
throwaway copy and checks that the requirements are merged into `openspec/specs/greeting/spec.md`.
The agent skills that `openspec init` writes are not committed.

```sh
python3 scripts/spec_trace.py check --project examples/openspec-demo        # TRACED
```

## License

The proposal, spec delta, design and tasks follow the structure of OpenSpec's templates, MIT
License, "Copyright (c) 2025 FISSION AI INC", rewritten for this sample.
