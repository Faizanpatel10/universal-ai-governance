# Using the framework in your project

Universal AI Governance stays in a directory of its own. Your project gets a few small files: rules and instructions for coding agents, a profile that says which checks apply, and a launcher. Every file is plain text, visible in your version control, and can be taken out again.

You need Linux on x86-64, Git and Python 3.11 or later. Your project must be a Git repository. The optional checks need more; see [Configure](#configure).

In the commands below, `~/universal-ai-governance` is where you cloned the framework. Use a full clone.

## Install

From the top directory of your project:

```sh
python3 ~/universal-ai-governance/scripts/uag.py detect                       # what was recognised, and which checks fit
python3 ~/universal-ai-governance/scripts/uag.py install --checks enforcement          # shows the plan, writes nothing
python3 ~/universal-ai-governance/scripts/uag.py install --checks enforcement --write  # does it
python3 governance/uag.py fetch                                               # downloads the tools you chose, no others
python3 governance/uag.py verify                                              # runs the checks
```

Without `--checks` you get rules and instructions only, and nothing is downloaded. Then:

1. Describe your project in `governance/instructions/project.md`: how to build and test it, what an agent must not do.
2. Run `python3 governance/uag.py upgrade --write`, which copies that text into the agent files.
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
python3 ~/universal-ai-governance/scripts/uag.py install --merge --agents claude,codex --write
```

## Configure

`uag-profile.json` decides. `python3 governance/uag.py check` says whether it is valid, and reports a misspelt section instead of ignoring it.

| Check | Section | What runs | Also needed | Download, about |
|---|---|---|---|---|
| `testing` | `testing` | your tests in Python, JavaScript, TypeScript or C#, on a copy without network | Node.js 24 for JavaScript and TypeScript | 40 to 800 MB per language |
| `enforcement` | `enforcement` | Semgrep, Gitleaks and policies | util-linux `unshare` | 500 MB |
| `supply-chain` | `supply_chain` | Trivy on lock files and configuration files | util-linux `unshare` | 2 GB, mostly the vulnerability database |

Tests must run with pytest, Mocha or `dotnet test`; no other test runner is supported. They run offline, so your dependencies must be there already: Python packages in `.venv`, JavaScript packages in `node_modules`, NuGet packages on disk with a `packages.lock.json`. If your tests need something else, leave `testing` out and record their run with `check_completion`.

The database is too old after 72 hours. The check is then `BLOCKED`, and `python3 governance/uag.py fetch` renews it.

Other tools are switched on by editing the profile: mutation testing, property-based testing, browser, container and API tests in [02-testing-and-validation](../02-testing-and-validation/integrations/README.md), exceptions and the evaluation of statements in [03-independent-enforcement](../03-independent-enforcement/integrations/README.md), and the specification workflows in [01-ai-governance](../01-ai-governance/README.md).

`verify` shows one line for each check and the full output of those that did not pass. It writes nothing to your project; `--reports DIR` keeps the reports.

| Exit code | Meaning |
|---|---|
| 0 | every selected check passed |
| 1 | a check failed, or the setup is damaged |
| 2 | `BLOCKED`: a tool or the framework is missing, so it is not known whether the project is good |
| 3 | inconclusive |

```sh
python3 governance/uag.py verify --only tests enforcement     # the others are listed as NOT_RUN
python3 governance/uag.py run check_completion check claims/R-1.json   # one tool on this project
```

The commit hook is separate and off. Nothing installs it unless you run `local_hook install` yourself.

## Work in a team

The files are committed, the place of the framework is not. After cloning your project, everyone does this once:

```sh
git clone https://github.com/Faizanpatel10/universal-ai-governance ~/universal-ai-governance
git config uag.home ~/universal-ai-governance      # or set UAG_HOME
python3 governance/uag.py check
```

All use the commit named in `governance/instructions/generated.lock.json`. With another one, `check` says which to check out.

## Upgrade

Update your checkout of the framework to the version you want. Until the project is upgraded too, its checks refuse to run.

```sh
python3 governance/uag.py upgrade            # shows the plan
python3 governance/uag.py upgrade --write
```

Only generated files change. If you edited one of them, the upgrade stops and names it. `--agents` adds or drops agents. Going to an older version works the same way and is announced as a downgrade.

## Roll back

```sh
python3 governance/uag.py rollback --write
```

This undoes the last install, upgrade or uninstall in this clone, one step only. It stops if one of the files was changed since. After undoing an upgrade, check out the framework's earlier commit as well; the command names it. After an uninstall the launcher is gone, so run it from the framework: `~/universal-ai-governance/scripts/uag.py rollback --write`. Older states are in your version control.

## Uninstall

```sh
python3 governance/uag.py uninstall --write
```

This removes generated files, takes the marked blocks out of merged files, and removes the setting `uag.home`. What remains:

- files you wrote or edited, such as `governance/instructions/project.md`, a changed `uag-profile.json`, and your `claims/` and `records/`. They are listed as `KEPT`;
- `.git/uag-previous/`, the copy that makes `rollback` possible. It is not part of your project's files, and you may delete it;
- the downloaded tools in `~/.cache/universal-ai-governance/`, which all your projects share.

If the commit hook is installed, uninstalling is refused until you remove the hook.

## Optional: one command for all projects

Nothing needs this. It writes one small file, `uag`, into a directory you name, and never replaces a file of the same name that it did not write.

```sh
python3 ~/universal-ai-governance/scripts/uag.py command install --bin ~/.local/bin
python3 ~/universal-ai-governance/scripts/uag.py command remove --bin ~/.local/bin
```

## Limits

- **It runs on your computer.** Whoever can change the project can change the profile or skip the checks. Independent enforcement needs CI and [branch protection](../03-independent-enforcement/ci/branch-protection.md), which is optional and not active in this repository. Ready-made workflows for other projects are not included.
- **The rules are instructions.** That an agent loads them does not mean that it follows them.
- **Not verified:** macOS, Windows, other processors, monorepos with several setups, and any real project. The recorded runs use small samples. Of the agents only Claude Code was started; the files for the others follow their vendors' documentation.
- Passing checks do not prove that software is correct.
