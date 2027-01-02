# Using the framework in your project

Universal AI Governance stays in a directory of its own. Your project gets a few small files: rules and instructions for coding agents, a profile that says which checks apply, and a launcher. Every file is plain text, visible in your version control, and can be taken out again.

## Requirements and supported platforms

**Supported: Linux on x86-64 with CPython 3.14.** macOS, Windows, ARM and other architectures are unverified; [what was tried](LIMITATIONS.md#platforms-and-versions).

- **CPython 3.14 and Git.** Your project must be a Git repository. With Python 3.11 the rules and agent files set up, but the optional checks do not work.
- **Network isolation** for the optional checks: util-linux `unshare`, iproute2's `ip`, and user namespaces open to ordinary programs. Ubuntu 24.04 closes them by default; this repository's CI opens them on its disposable machine with `sysctl kernel.apparmor_restrict_unprivileged_userns=0`, which on your computer is a system-wide security setting and your decision. Docker's default settings refuse them too.
  - Without isolation, `enforcement`, `supply-chain` and AI evaluation are `BLOCKED`. The message names `unshare` only, also when `ip` is what is missing.
  - **`testing`, API and browser runs go on with the network open.** `verify` does not show it; only their reports say `not isolated`.
  - Container tests are never isolated.
- **Per check:** Node.js 24 for JavaScript, TypeScript and the npm-based tools, the .NET SDK for C#, Docker for container tests.

In the commands below, `~/universal-ai-governance` is where you cloned the framework. Use a full clone, and keep it: your project runs the framework from there.

```sh
git clone https://github.com/Faizanpatel10/universal-ai-governance ~/universal-ai-governance
```

This is a public preview. Read [the known limitations](LIMITATIONS.md) before you rely on it. [Examples](EXAMPLES.md) shows a whole run with its output.

## Install

From the top directory of your project:

```sh
python3 -I -S ~/universal-ai-governance/scripts/uag.py detect                       # what was recognised, and which checks fit
python3 -I -S ~/universal-ai-governance/scripts/uag.py install --checks enforcement          # shows the plan, writes nothing
python3 -I -S ~/universal-ai-governance/scripts/uag.py install --checks enforcement --write  # does it
python3 -I -S governance/uag.py status                                              # selection and cache presence for all 21 integrations
python3 -I -S governance/uag.py fetch                                               # downloads the tools you chose, no others
python3 -I -S governance/uag.py verify                                              # runs the checks
```

`detect` lists observed languages and candidate component roots based on manifest locations. It does not validate a test runner or establish support for a monorepo. For a mixed project, review the setup and test command of each component separately; this version does not orchestrate independent component configurations.

Without `--checks` you get rules and instructions only, and nothing is downloaded. Then:

1. Describe your project in `governance/instructions/project.md`: how to build and test it, what an agent must not do.
2. Run `python3 -I -S ~/universal-ai-governance/scripts/uag.py --project . upgrade --write`, which copies that text into the agent files.
3. Review the new files and commit them.

| File | Purpose | Whose |
|---|---|---|
| `governance/RULES.md` | the binding rules | generated |
| `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `opencode.json`, `.agents/rules/uag-governance.md` | what each agent reads. `--agents claude,codex` limits them | generated |
| `governance/instructions/project.md` | your instructions for agents | yours |
| `uag-profile.json` | which checks apply | yours |
| `governance/uag.py` | the launcher | generated |
| `governance/instructions/generated.lock.json` | hashes of the generated files, and the framework's commit | generated |

One setting is made in your clone's own Git configuration: `uag.home`, the place of the framework. Nothing is written to your home directory by installing.

## Add it to an existing project

A file that is already there is never replaced. If one is in the way, the command names it, writes nothing and exits with 3.

- `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`: with `--merge` your text stays as it is, byte for byte, and a marked block is added after it.
- `opencode.json` and other files cannot be merged. Move yours, or leave that agent out with `--agents`.
- An existing `uag-profile.json` or `governance/instructions/project.md` is used as it is. `--checks` then adds nothing; edit the profile.
- If the project already uses Spec Kit, GSD Core or OpenSpec, the new profile selects it. If it uses two, installing is refused, because they are alternatives.

```sh
python3 -I -S ~/universal-ai-governance/scripts/uag.py install --merge --agents claude,codex --write
```

## Configure

`uag-profile.json` decides. `python3 -I -S governance/uag.py check` says whether it is valid, and reports a misspelt setting, with its place, instead of ignoring it. An existing profile is checked before anything is installed. Every setting is listed in [Configuration](CONFIGURATION.md).

| Check | Section | What runs | Also needed | Download, about |
|---|---|---|---|---|
| `testing` | `testing` | your tests in Python, JavaScript, TypeScript or C#, on a copy | Node.js 24 for JavaScript and TypeScript | 40 to 800 MB per language |
| `enforcement` | `enforcement` | Semgrep, Gitleaks and policies | [network isolation](#requirements-and-supported-platforms) | 500 MB |
| `supply-chain` | `supply_chain` | Trivy on lock files and configuration files | [network isolation](#requirements-and-supported-platforms) | 2 GB, mostly the vulnerability database |

Tests must run with pytest, Mocha or `dotnet test`; no other test runner is supported. They are run offline where [isolation](#requirements-and-supported-platforms) works, and nothing is installed for them, so your dependencies must be there already: Python packages in `.venv`, JavaScript packages in `node_modules`, NuGet packages on disk with a `packages.lock.json`. If your tests need something else, leave `testing` out. `check_completion` can keep the output of another command as an observation, but only `python3 -m unittest` and the framework's own tools can support a claim.

The check passes only if at least one test passed and none was skipped or is expected to fail. A pytest test marked `xfail` that passes fails the check too, also with `strict=False`: remove the mark once the test passes. Every test that `requirements.json` lists in `required_tests` must have been executed and passed: one that is missing, removed, deselected or hidden by Mocha's `.only` fails it. A .NET test project is built and its assembly tested, so run settings and filters in the project file have no effect. An optional test may be skipped if `requirements.json` names it with a reason in `allowed_skips`.

The database is too old after 72 hours. The check is then `BLOCKED`, and `python3 -I -S governance/uag.py fetch` renews it.

Other tools are switched on by editing the profile: mutation testing, property-based testing, browser, container and API tests in [02-testing-and-validation](../02-testing-and-validation/integrations/README.md), exceptions and the evaluation of statements in [03-independent-enforcement](../03-independent-enforcement/integrations/README.md), and the specification workflows in [01-ai-governance](../01-ai-governance/README.md).

### See which integrations apply

`status` lists all 21 pinned upstreams, their selection and their local cache-directory presence. A `SELECTED` upstream is needed by a configured check; `MANUAL_SELECTED` and `MANUAL_OPTIONAL` need separate activation, and `INSTRUCTIONS_ONLY` is a convention rather than a runtime. `UNKNOWN` means there is no valid installed profile from which to determine selection. The other entries are `NOT_SELECTED` or `NOT_CONFIGURED`. Only an existing directory is reported as `PRESENT_UNVERIFIED`; this is not a validated pin, an installed plugin, an available runtime or successful verification. Every runtime is `NOT_RUN` and availability is `NOT_CHECKED`. Status neither downloads nor runs upstreams, and exit 0 means the report was produced, not that the setup is valid. Read the `setup` field and each entry. Use `--json` for the `uag-status/1` result.

```sh
python3 -I -S governance/uag.py status --json
```

### Read the verification result

`verify` shows one line for each check and the last 12 diagnostic lines of those that did not pass, not counting blank lines at the end. When output is truncated, it says so explicitly. Use `--verbose` for all captured diagnostic lines (stdout and stderr of the non-passing checks); review them for sensitive information before sharing. It writes nothing to your project; `--reports DIR` keeps the reports. An earlier report there is replaced. If another file has the name of a report, or a link is on the way, nothing is run. For each file in `claims/` everything it cites is run again and compared with the record. The line `required tests` compares `requirements.json` with all the tests that were executed; a test that no selected check can run is `BLOCKED`.

| Exit code | Meaning |
|---|---|
| 0 | no executed check failed, was blocked or inconclusive; can be setup-only, partial or not applicable |
| 1 | a check failed, or the setup is damaged |
| 2 | `BLOCKED`: a tool or the framework is missing, so it is not known whether the project is good |
| 3 | inconclusive |

The output labels its scope: `SETUP_ONLY` (no project checks selected or executed), `PARTIAL` (some selected checks were not run), or `ALL_SELECTED` (all selected checks were invoked, including any that fail, block or are not applicable). None means every requirement has been verified. The exit codes are unchanged. Machine consumers should inspect the versioned `uag-verify/1` JSON's `scope`, `checks_verdict`, per-check results, counts and separate `required_tests` comparison, not only the process exit code. The `verdict` field follows the established exit-code contract; `checks_verdict` distinguishes no execution, partial coverage and not-applicable results even when the exit code is zero. A preflight refusal reports `scope: NOT_RUN`; other interruptions report `scope: INCOMPLETE`. Both carry an error. If the framework is not found, the launcher itself prints such a result for `verify --json` and `status --json`: `BLOCKED`, `scope: NOT_RUN`, exit code 2. Wrong arguments, or a Python that cannot be identified, are still answered in text on standard error, with exit code 2: if there is no JSON on standard output, nothing is known about the project, whatever the reason.

```sh
python3 -I -S governance/uag.py verify --json                     # structured report for automation
python3 -I -S governance/uag.py verify --verbose                  # full captured failure diagnostics
python3 -I -S governance/uag.py verify --only tests enforcement     # the others are listed as NOT_RUN
python3 -I -S governance/uag.py run check_completion check claims/R-1.json   # one tool on this project
```

The commit hook is separate and off. Nothing installs it unless you run `local_hook install` yourself. It needs the `enforcement` check and one more tool, pre-commit, which `governance/uag.py fetch` does not download:

```sh
python3 -I -S ~/universal-ai-governance/scripts/upstreams.py fetch ENF-14 --cache ~/.cache/universal-ai-governance/upstreams
python3 -I -S governance/uag.py run local_hook install
python3 -I -S governance/uag.py run local_hook status
python3 -I -S governance/uag.py run local_hook remove
```

In `.git/uag` it replaces and removes only its own two files. If you use another cache, give the same one to `fetch`.

### Start it with `-I -S`

Always type `python3 -I -S`, and use a `python3` that is not part of the project. Python can load files at its start, and modules from any folder in `PYTHONPATH`, in which an empty entry (`PYTHONPATH=$PYTHONPATH:/x` with nothing set before) means the current folder. A project's `json.py` or `sitecustomize.py` could then print `PASS` or `ACCEPTED` in the framework's place. `-I` and `-S` switch that off. The framework starts its own tools in that way, and so do the commit hook and the optional command `uag`.

Two variables work in spite of `-I`: `PYTHONEXECUTABLE` and `__PYVENV_LAUNCHER__` tell Python which program it is. The framework does not believe them. It asks the kernel which program runs (`/proc/self/exe`), starts again without them, and passes neither on. Where there is no `/proc` and one of them is set, it prints `BLOCKED`. One case is left: if the named program has a complete copy of Python's library beside it that was made for this purpose, that library runs before any program of the framework, also with `-I -S`. So where a project or somebody else may have set variables, for example through `direnv`, take them out before Python starts:

```sh
env -u PYTHONEXECUTABLE -u __PYVENV_LAUNCHER__ python3 -I -S ~/universal-ai-governance/scripts/uag.py --project . verify
```

The commit hook and the command `uag` do this by themselves.

Without `-I -S` a program starts itself again with them, so most modules of a project are not used. This cannot help against what has run by then:

- in a folder that `PYTHONPATH` names: `sitecustomize.py`, `usercustomize.py`, and modules that Python itself needs to start, such as `encodings.py`;
- the `.pth` files and `sitecustomize.py` of an active virtual environment, such as the project's `.venv`;
- a `python3`, or a library that `LD_PRELOAD` names, that is itself a file of the project.

Do not rely on a verdict from such a start. `governance/uag.py` is a file of the project as well: whoever changes it changes what it prints. `check` reports an edited launcher, but only a launcher that was not edited calls it. To judge a project that you do not trust, start the framework's own copy: `python3 -I -S ~/universal-ai-governance/scripts/uag.py --project . verify`.

A commit hook or a command `uag` from before this change has to be installed again, and the launcher has to be replaced; see [Upgrade](#upgrade). `local_hook status` compares the hook, its settings and its Python with what `install` would write now, and names a difference. It does not look at `PATH`, `BASH_ENV` or a library in `LD_PRELOAD`, which the shell of the hook follows.

## Work in a team

The files are committed, the place of the framework is not. After cloning your project, everyone does this once:

```sh
git clone https://github.com/Faizanpatel10/universal-ai-governance ~/universal-ai-governance
git config uag.home ~/universal-ai-governance      # or set UAG_HOME
python3 -I -S governance/uag.py check
```

All use the commit named in `governance/instructions/generated.lock.json`. With another one, `check` says which to check out.

## Upgrade

Update your checkout of the framework to the version you want. Until the project is upgraded too, its checks refuse to run.

```sh
python3 -I -S ~/universal-ai-governance/scripts/uag.py --project . upgrade            # shows the plan
python3 -I -S ~/universal-ai-governance/scripts/uag.py --project . upgrade --write
```

Start the framework's own `uag.py` here, not `governance/uag.py`. The launcher in the project is the old one until the upgrade is done. One from before the change described under [Start it with `-I -S`](#start-it-with--i--s) lets files of the project, or `PYTHONPATH`, answer in the framework's place, and could print that an upgrade was done which never ran. Then install the other two again, if you use them:

```sh
python3 -I -S ~/universal-ai-governance/scripts/uag.py command install --bin ~/.local/bin
python3 -I -S governance/uag.py run local_hook install
python3 -I -S governance/uag.py run local_hook status
```

Only generated files change. If you edited one of them, the upgrade stops and names it. `--agents` adds or drops agents. Going to an older version works the same way and is announced as a downgrade.

## Roll back

```sh
python3 -I -S governance/uag.py rollback --write
```

This undoes the last install, upgrade or uninstall in this clone, one step only: files with their permissions, directories, and the setting `uag.home`. It stops if one of the files or the setting was changed since, or if the kept state is incomplete. If an action was interrupted, for example by a power failure, `check` says so and `rollback --write` puts everything back, whatever moment it was; until then nothing else is changed. Two of these commands cannot run in one clone at the same time. After undoing an upgrade, check out the framework's earlier commit as well; the command names it. The launcher is then the earlier one again, with its weakness. After an uninstall the launcher is gone, so run it from the framework: `~/universal-ai-governance/scripts/uag.py rollback --write`. Older states are in your version control.

## Uninstall

```sh
python3 -I -S governance/uag.py uninstall --write
```

This removes generated files, takes the marked blocks out of merged files, and gives the setting `uag.home` the value it had before. Directories are removed only if the framework made them and they are empty. What remains:

- files you wrote or edited, such as `governance/instructions/project.md`, a changed `uag-profile.json`, and your `claims/` and `records/`. They are listed as `KEPT`;
- `.git/uag-previous/`, the copy that makes `rollback` possible. It is not part of your project's files, and you may delete it;
- the downloaded tools in `~/.cache/universal-ai-governance/`, which all your projects share;
- `~/.cache/pre-commit`, if the commit hook ever ran. pre-commit creates it.

If the commit hook is installed, uninstalling is refused until you remove the hook.

A file that is a link, that has several names (a hard link), or that lies behind a linked directory is never written; the command names it as a conflict.

## Optional: one command for all projects

Nothing needs this. It writes one small file, `uag`, into a directory you name, and never replaces a file of the same name that it did not write.

```sh
python3 -I -S ~/universal-ai-governance/scripts/uag.py command install --bin ~/.local/bin
python3 -I -S ~/universal-ai-governance/scripts/uag.py command remove --bin ~/.local/bin
```

## Limits

- **It runs on your computer.** Whoever can change the project can change the profile or skip the checks. Independent enforcement needs CI and [branch protection](../03-independent-enforcement/ci/branch-protection.md), which is optional and not active in this repository. Ready-made workflows for other projects are not included.
- **The rules are instructions.** That an agent loads them does not mean that it follows them.
- **Not verified:** macOS, Windows, other processors, monorepos with several setups, and any real project. The recorded runs use small samples. Of the agents only Claude Code was started; the files for the others follow their vendors' documentation.
- Passing checks do not prove that software is correct.

The full list, with the review status of the framework itself: [Known limitations](LIMITATIONS.md).
