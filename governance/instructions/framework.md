## Governance workflow

Read [`governance/RULES.md`](governance/RULES.md) before doing anything. Those rules are binding, and where the steps below or any third-party skill conflict with them, the rules win. These steps apply to every project that adopts Universal AI Governance.

### Running the framework's tools

If the project has `governance/uag.py`, it was set up by the framework, whose scripts are kept outside the project. There, run every `scripts/NAME.py ACTION ...` named below as `python3 -I -S governance/uag.py run NAME ACTION ...`; the project and the tools are filled in. `python3 -I -S governance/uag.py verify` runs all checks that `uag-profile.json` selects. Keep `-I -S`: without them, files that `PYTHONPATH` or an active `.venv` names can answer in the framework's place, so such an answer supports no claim. The same holds if `PYTHONEXECUTABLE` or `__PYVENV_LAUNCHER__` is set: unset them first. To upgrade a project, start `scripts/uag.py --project DIR upgrade` of the framework's checkout, not the project's launcher. If it prints BLOCKED because the framework or a tool is missing, nothing was checked: report that, and do not download or install anything without the owner's approval.

### Superpowers skills

Superpowers is an optional third-party plugin, pinned to version 7.1.0. If it is installed, use these skills at these points. They are instructions to you: nothing checks that you followed them.

| When | Skill |
|---|---|
| Before multi-step work, when no specification workflow is selected | `superpowers:writing-plans`, then `superpowers:executing-plans` |
| Before writing implementation code | `superpowers:test-driven-development` |
| On any bug, test failure or unexpected behaviour | `superpowers:systematic-debugging` |
| Before saying work is complete, fixed or passing | `superpowers:verification-before-completion` |

Skills that commit, merge, push, open pull requests or start subagents, such as `finishing-a-development-branch` and `subagent-driven-development`, need the owner's approval first.

### Specification workflow

A project may select one specification workflow in `uag-profile.json`: GitHub Spec Kit, GSD Core or OpenSpec. They are alternatives; selecting more than one is an error, and `scripts/workflow_profile.py check` rejects it. When one is selected:

- Use its own steps for specification, planning, task tracking, implementation, workflow verification and session state, and do not also plan with Superpowers. With GSD Core, `/gsd-verify-work` verifies a phase.
- Superpowers still applies for test-driven development and systematic debugging.
- Each task names the requirement it implements, and each required test names it too. Before saying a requirement is done, `scripts/spec_trace.py check` must print TRACED, where the project has it.
- Run the workflow's tools from the project, never with a global install, and keep their hosted calls off: for OpenSpec pass `--scope project` to `init` and set `OPENSPEC_TELEMETRY=0`.

`python3 -I -S scripts/workflow_profile.py ownership --project DIR` prints who owns each step. The workflows' steps are instructions to you: only their results are checked.

### Completion claims

Where the project has `scripts/check_completion.py` or `governance/uag.py`, record verification with its `run` command and claim completion only after its `check` command prints ACCEPTED. It runs the evidence again to say so. BLOCKED means that something could not be run, and CONSISTENT, from `--recorded`, that only the records were read; neither supports a claim. Only the test runners it names are evidence; the output of any other command is kept as an observation. Otherwise state which evidence status applies (PASS, FAIL, BLOCKED, NOT_RUN, NOT_APPLICABLE or PARTIAL), with the command and its result.

### Enforcement checks

Where `uag-profile.json` has an `enforcement` section, `scripts/enforce.py run` must print PASS before you claim completion, and the claim must cite its recorded run. Your own judgement or statement never replaces a failed or blocked check. Do not switch a check off, add an exception, weaken a policy or rule, or pass the commit hook by (`--no-verify`, `SKIP`) without the owner's approval; report the finding instead. A finding that you believe is false needs proof and the owner's decision.

The same holds for a `supply_chain` section and `scripts/supply_chain.py run`: a known vulnerability, an outdated database or an unassessed file is reported, never excepted by you. Where the profile has an `ai_evaluation` section, write your final statement to `claims/statements/` and run `scripts/ai_evaluation.py run`.

Changes to workflows, policies, profiles, the CI policy or the tests that judge your work need the owner's review. Never approve them, set a commit status, or change branch protection yourself. A local run of act or `scripts/ci.py` is not evidence that GitHub ran anything.

### Library documentation

Context7 is optional and off by default. When the owner has enabled it, look up version-specific documentation before relying on an API you have not verified in this project. Mark each API statement SOURCED, with the library id, the version served and the date, or ASSUMED. Never put project code, file contents, secrets or personal data in a query. If the lookup fails or serves a different version, say NOT GROUNDED and do not guess. Documentation lookups reduce invented APIs; they do not guarantee correct code.
