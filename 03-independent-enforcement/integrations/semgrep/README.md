# ENF-18 Semgrep

**Status:** `INTEGRATED` in Phase 3A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3a/record.json`, criterion P3A-AC08.

| | |
|---|---|
| Upstream | [Semgrep](https://github.com/semgrep/semgrep), static analysis by code patterns |
| Pin | PyPI `semgrep` 1.190.0, commit `59a2f3607a3f960ceec6f7e7f1d2b48292d15e68` (tag `v1.190.0`), with every dependency by SHA-256 in `runtime/requirements.lock` |
| License | LGPL-2.1 for the engine, "Semgrep Inc."; the package metadata says LGPL-2.1-or-later. The registry rules have another license and are not used |
| Cost | Free as used. Semgrep's hosted platform and its Pro engine need an account and are not used |
| Platform | Upstream: Python 3.10 or later on Linux, macOS and Windows. Tested: Linux x86-64, CPython 3.14. The lock holds wheels for that platform only |
| Network | None during a run: no metrics, no version check, no registry, and no network where `unshare -rn` works. Fetching contacts `pypi.org` and `files.pythonhosted.org` |
| Observed | 2026-12-29 |

## What is integrated

Fifteen original rules in `03-independent-enforcement/rules/security.yaml`, five for each of Python, JavaScript with TypeScript, and C#:

| Rule | Finds |
|---|---|
| `-sql-string` | SQL text built from a value |
| `-command` | commands run by a shell, or built from a value |
| `-deserialization` | formats that can run code when they are read |
| `-tls-verification` | certificate checks switched off |
| `-hardcoded-credential` | a literal in a variable, field or argument named like a credential |

`rules/cases.json` holds vulnerable and compliant code for each. Every run scans the vulnerable cases too; a rule that misses its own case blocks the run. Rules from the Semgrep registry may not be redistributed, so none is included or needed.

## What the adapter changes

- `nosemgrep` comments, a project's `.semgrepignore` and Semgrep's default ignore list, which leaves out `tests/`, have no effect. Neither has a `.git` in a directory above the scan. An exception goes in `uag-profile.json`: one rule, one file, one exact source line.
- A file that cannot be parsed, a scan error and an unscanned file are `BLOCKED`, not clean.
- The report keeps rule, file and line, never the source text, because that could be a credential.

## Findings

- The first run on this repository gave one false positive in a test: an f-string inside an argument list passed to `execute`. The rule was made more exact and the case added to `cases.json`; no exception was needed.
- Advisories: five for `mcp` 1.29.0, one of them High, and two for `wcmatch` 8.5.2. `semgrep scan` loads both packages but does not reach the affected code. Details: [ADVISORIES.md](../ADVISORIES.md).

## Limits

- Patterns, not proof. SQL assembled over several statements, a wrapper function or another library is not found. **No finding does not mean that there is no vulnerability.**
- Other languages are not covered. The policies require the static check only where a covered language is found.
