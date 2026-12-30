# ENF-20 Trivy

**Status:** `INTEGRATED` in Phase 3B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3b/record.json`, criterion P3B-AC08.

| | |
|---|---|
| Upstream | [Trivy](https://github.com/aquasecurity/trivy), a scanner for known vulnerabilities and misconfigurations |
| Pin | release archive `trivy_0.77.0_Linux-64bit.tar.gz`, commit `4443afacf0ed5869ea54462418ba06d9aaecdc0d` (tag `v0.77.0`), SHA-256 `c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6` |
| Origin | Immutable release; the project's checksums file matches, and its GitHub attestation names this commit and Trivy's own release workflow. Not a version affected by the compromise of March 2026 (CVE-2026-33634) |
| License | Apache-2.0, "Copyright 2019-2020 Aqua Security Software Ltd." |
| Cost | Free. No account |
| Platform | Upstream: Linux, macOS, Windows and others. Tested and pinned: Linux x86-64 |
| Network | None while scanning. Fetching contacts `github.com` and, for the database, `ghcr.io` |
| Observed | 2026-12-30 |

## Use

```sh
python3 scripts/upstreams.py fetch --cache DIR ENF-20             # the program and today's database
python3 scripts/trivy_database.py check --cache DIR               # later: is the database still usable?
python3 scripts/trivy_database.py fetch --cache DIR               # network: a newer one
python3 scripts/supply_chain.py run --project P --cache DIR --report records/supply-chain.report.json
```

A project opts in with a section in `uag-profile.json`:

```json
"supply_chain": {
  "approvers": ["owner"],
  "fail_on": ["HIGH", "CRITICAL"],
  "database_max_age_hours": 72,
  "images": ["postgres@sha256:..."],
  "exceptions": [],
  "unassessed": []
}
```

From then on no completion claim in that project is accepted without a passing `supply_chain` report, made with a database that is still recent when the claim is checked.

## Results

| Result | Code |
|---|---|
| `PASS` | nothing at a failing severity; lower ones are counted and listed |
| `FAIL` | `E_VULNERABILITY`, `E_MISCONFIGURATION`: a violation of the policy |
| `BLOCKED` | `E_DATABASE_MISSING`, `E_DATABASE_ALTERED`, `E_DATABASE_OUTDATED` |
| `BLOCKED` | `E_TOOL_UNAVAILABLE`, `E_SCAN_FAILED`: missing, stopped or failed, or a planted control was not reported |
| `BLOCKED` | `E_UNASSESSED`: a file or image that Trivy cannot judge. Never called clean |

An exception names one advisory, one file or image, one package and its exact `version`, with `reason`, `approved_by`, `approved_on` and `expires`. It covers nothing else, fails the run when it matches nothing, and ends on its date. It may name `controls`, conditions that the run must confirm by trying them: `semgrep-scan-only` and `no-network`. If one is not confirmed, the finding fails. `unassessed` accepts one named target with a reason.

**What a project cannot do:** `.trivyignore`, `trivy.yaml` and `trivy:ignore` comments have no effect. `fail_on` cannot leave out `HIGH` or `CRITICAL`, and the database may be at most a week old.

## What is scanned

- Lock files and pinned requirements of npm, Yarn, pnpm, Bun, pip, Poetry, Pipenv, uv, NuGet, Go, Cargo, Composer, Bundler, Hex and Pub. Development packages are included. Only npm, pip and NuGet are tried in the verification; that development packages are read was also tried once by hand for pnpm, Bun, Poetry, uv and Composer.
- Dockerfiles, Kubernetes, Terraform, CloudFormation and Helm files, with the rules built into the pinned version.
- Images, exported by `docker save`. No container is created or started.

## Limits

- The database changes every few hours, so its hash cannot be pinned. The download is checked against the registry's digests, and its files are hashed again before each scan. Nobody signs it.
- Trivy knows published advisories. It does not say whether the affected code can be reached, and a finding may be missing for weeks.
- By default Trivy leaves development packages out without saying so. The adapter turns that off, and every run plants one that must be found. For `Pipfile.lock` the option has no effect, so one with development packages is `E_UNASSESSED`.
- Java archives, dependency files without a lock and Compose files are `E_UNASSESSED`. A format this adapter does not know at all is not mentioned.
- Chromium and other single programs without package data cannot be judged; see [ADVISORIES.md](../ADVISORIES.md).
