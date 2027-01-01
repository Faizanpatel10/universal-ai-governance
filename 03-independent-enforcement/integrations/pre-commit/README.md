# ENF-14 pre-commit

**Status:** `INTEGRATED` in Phase 3A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3a/record.json`, criterion P3A-AC06.

| | |
|---|---|
| Upstream | [pre-commit](https://github.com/pre-commit/pre-commit), which runs checks before Git makes a commit |
| Pin | PyPI `pre-commit` 4.7.0, commit `65bb884a567e8be6adc51e8bfbcf26f708eb35a2` (tag `v4.7.0`), with every dependency by SHA-256 in `runtime/requirements.lock` |
| License | MIT, "Copyright (c) 2014 pre-commit dev team: Anthony Sottile, Ken Struys" |
| Cost | Free. No account |
| Platform | Upstream: Python 3.11 or later on Linux, macOS and Windows. Tested: Linux x86-64, CPython 3.14. The lock holds wheels for that platform only |
| Network | None with this configuration, which names one local hook. pre-commit clones hook repositories only when a configuration names them; this one names none. Fetching contacts `pypi.org` and `files.pythonhosted.org` |
| Observed | 2026-12-29 |

## What is integrated

`scripts/local_hook.py` installs, inspects and removes one hook for one clone, on request only. The hook runs `scripts/enforce.py run --staged` on what the commit would record.

```sh
python3 -I -S scripts/local_hook.py install --project P --cache DIR
python3 -I -S scripts/local_hook.py status  --project P --cache DIR
python3 -I -S scripts/local_hook.py remove  --project P --cache DIR
```

- Everything it writes is inside `.git/`: `uag/pre-commit-config.yaml`, `uag/last-run.json` and `hooks/pre-commit`. No file of the working tree and no global Git configuration changes.
- An existing hook is kept: pre-commit moves it to `pre-commit.legacy`, runs it first, and puts it back on removal.
- It refuses to install where a hook would be lost or another repository affected: `core.hooksPath` is set, the project is a linked worktree, pre-commit already manages the hook, or both `pre-commit` and `pre-commit.legacy` exist.
- A missing or altered tool, a finding and an unusable profile all refuse the commit. pre-commit itself exits 1 for each and prints the exit code of the checks.

## A local hook is not independent enforcement

It can be passed by with `git commit --no-verify`, `SKIP=uag-enforcement`, by deleting the hook, or by committing from another clone or tool. The verifier demonstrates the first two. The hook gives early feedback; the same checks must also run where the author cannot switch them off, which is Phase 3B.

## Findings

- pre-commit keeps a small database in `~/.cache/pre-commit`, or in `PRE_COMMIT_HOME`. Installing and removing through `local_hook.py` use a temporary one. When the hook runs on a commit, it creates the real one.
- The hook file names the Python of the cache. If that is gone, pre-commit's own template looks for `pre-commit` on `PATH` and otherwise refuses the commit.
- The hook keeps the Python it was installed with. `install` takes the one that the kernel says is running, refuses one that belongs to the project, and lets the hook unset `PYTHONEXECUTABLE` and `__PYVENV_LAUNCHER__`. `status` compares the hook and its settings with what `install` would write now; without `--cache` it prints `BLOCKED`, because nothing was compared. It notices a change only when somebody runs it.
- The history is not scanned at each commit, only by a full `enforce.py run`.

## Limits

- Only the `pre-commit` hook type. Merges without a conflict and rebases do not run it.
- The repository's top directory must be the project.
