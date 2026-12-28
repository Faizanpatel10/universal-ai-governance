# Tasks

Each task names the requirement it implements, so that Universal AI Governance can trace it.

## 1. Greeting by name

- [x] 1.1 Add failing tests for Requirement: Greeting by name (ordinary and padded name) to test_greet.py; verify they fail on the current code
- [x] 1.2 Strip surrounding whitespace in greet.py for Requirement: Greeting by name; verify with python3 -m unittest -v test_greet

## 2. Blank name fallback

- [x] 2.1 Add failing tests for Requirement: Blank name fallback (empty and whitespace-only name) to test_greet.py; verify they fail on the current code
- [x] 2.2 Greet blank names as "friend" in greet.py for Requirement: Blank name fallback; verify with python3 -m unittest -v test_greet

## Workflow follow-up

- Validate with `openspec validate handle-blank-names --strict`, then archive with `openspec archive handle-blank-names --yes`.
