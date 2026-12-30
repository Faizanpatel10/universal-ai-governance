# ENF-19 Gitleaks

**Status:** `INTEGRATED` in Phase 3A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3a/record.json`, criterion P3A-AC09 and P3A-AC10.

| | |
|---|---|
| Upstream | [Gitleaks](https://github.com/gitleaks/gitleaks), which finds credentials in files and Git history |
| Pin | release archive `gitleaks_8.30.1_linux_x64.tar.gz`, commit `83d9cd684c87d95d656c1458ef04895a7f1cbd8e` (tag `v8.30.1`), SHA-256 `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb`; the binary is the one Phase 0 pinned |
| License | MIT, "Copyright (c) 2019 Zachary Rice" |
| Cost | Free. No account |
| Platform | Upstream: Linux, macOS and Windows. Tested and pinned: Linux x86-64 |
| Network | None. Fetching contacts `github.com` |
| Observed | 2026-12-29 |

## What is integrated

`scripts/enforce.py` scans the project's files and, with `"history": true`, every commit of every ref in a throwaway mirror. Both scans hold a planted token made up at run time; a scan that does not report it is `BLOCKED`.

- `gitleaks:allow` comments and a project's `.gitleaks.toml` and `.gitleaksignore` have no effect.
- Values are redacted, and author, address and commit message are left out of the report.

## The one exception in this repository

Gitleaks reports line 63 of `01-ai-governance/integrations/upstreams.lock.json` with the rule `generic-api-key`, because the file name `api.js` before a long value looks like an API key. The value is the SHA-256 of `dist/lib/api.js` in the public npm package `@upstash/context7-mcp` 4.9.20, checked against the package itself. The verifier repeats that check in every run.

The root `uag-profile.json` excepts it with Gitleaks' narrowest mechanism: an allowlist with one `targetRules` entry AND one exact path AND one exact match. It names the hash and the text before it. Findings are counted as excepted, not hidden. Only hexadecimal digests can be excepted at all, and an exception that matches nothing fails the run. In throwaway repositories the verifier shows that another value in that place or beside it, the same value under another name, the same line in another file and a token in the same file are all still found.

## Findings

- `gitleaks git` on a directory that is no repository prints an error and exits 0 with "no leaks found". The adapter reads the log and blocks.
- By default merge commits are not scanned. The adapter adds `--diff-merges=first-parent`, so a secret added while merging is found.
- Its default exit code for findings, 1, also means an error. The adapter asks for 3.
- Advisories: the affected SSH code of `x/crypto` is not in the binary; for some data formats reachability is not proven either way. Details: [ADVISORIES.md](../ADVISORIES.md).

## Limits

- Rules and entropy. A password in plain words, an encoded or encrypted value, and files that Git ignores are not found.
- A shallow clone is `BLOCKED`. Commits that no ref reaches are not scanned.
- **No finding does not prove that no secret leaked.** A leaked credential must be revoked, not only removed.
