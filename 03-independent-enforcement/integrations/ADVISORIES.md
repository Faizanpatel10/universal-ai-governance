# Dependency advisories of the enforcement tools

Reviewed on 2026-12-29 for the pinned versions, with OSV and the Go vulnerability database. Severities are those of the GitHub or Bitnami records. No newer release of Conftest, Semgrep or Gitleaks existed that day. For pre-commit's locked packages no advisory was known.

**One High advisory concerns code that Conftest runs on project files: GO-2026-7038.** It is a denial of service, not a way to pass a check. The adapter now refuses the input that triggers it. That is a mitigation in this repository, **not a fix**: the pinned Conftest is still vulnerable.

## Words used here

- **Confirmed not reachable**: the affected function is not in the pinned binary, or the traced command loads the package without calling the affected part and nothing in UAG's configuration can lead there.
- **Ruled out by isolation**: the function is in the binary but needs a network peer or a running server. The adapter starts none and gives the tools only the loopback interface.
- **Unassessed**: the function is in the binary and handles data formats. No traced run entered it. That is an observation, not proof.
- **Reachable**: a traced run entered it.

Method: the names of affected functions were compared with the function tables of the two Go binaries. Then the unmodified adapter ran on a copy of this repository and on a hostile sample (archives in several formats, mail-like commit messages, odd JSON), with breakpoints on every affected function in the pinned binaries and a call trace in Semgrep's Python process.

## Reachable, mitigated: GO-2026-7038 (CVE-2026-97050, High), Conftest

Go 1.27.1's `encoding/json` builds an error for every number that does not fit, each with the full path to it. The policies read `uag-profile.json`, `requirements.json`, `claims/*.json` and `records/*.json` of the checked project, so whoever writes those files controls the input.

Measured with the pinned binary: a file of 160 kB with one long key and 10,000 numbers `1e999` took 9.5 seconds, a valid file of that size 0.05 seconds. Time grows with the path length times the number of errors; memory stayed below 100 MB.

- Before the mitigation a run could be slowed down for up to 600 seconds per call, and then ended `BLOCKED`.
- Fixed in Go 1.27.5. No Conftest release is built with it yet. When one is, pin it; the limits below stay useful.

### Mitigation in the adapter

`scripts/safe_documents.py` checks every document before Conftest starts: the project's, the facts the adapter writes, and the control documents.

| Refused | Limit |
|---|---|
| size | 1 MiB per document, 8 MiB and 500 documents per run; regular files only |
| nesting, values, names | 32 levels, 100,000 values, 1,024 characters per name |
| numbers | NaN, Infinity, what overflows or vanishes as a 64-bit float, integers beyond 2^53 - 1, more than 40 characters |
| malformed | not UTF-8 or not JSON, a name given twice, half a surrogate pair |
| types | a known field of a profile, requirement, claim or record with a value of another type |

- The checks have limits of their own: the file is read up to the limit only, nesting and values are counted in one pass before the parser runs, and no number is converted before its length is known.
- Conftest gets the bytes that were checked, written by the adapter to a private directory. The project's file is not opened again, and a document that changes during the run blocks it.
- Conftest runs for at most 60 seconds, with 1 GiB of memory and 8 MiB of output. Semgrep and Gitleaks have limits of 600 seconds and 256 MiB per written file, but none for memory, because what they need grows with the project.
- A refusal is `BLOCKED` with `E_INPUT_REFUSED`; an unusable profile is `FAIL` with `E_PROFILE`. Neither can support a completion claim.

The verifier shows in each run that the trigger still produces the error of the affected decoder when the pinned Conftest is run directly, and that Conftest is not started for it through the adapter.

What remains: running Conftest directly on files from others is unsafe. The policies in `policies/` are read without these checks, because they belong to this repository. A trigger other than unrepresentable numbers is not known, but is not excluded either; the limits on time, memory and output are for that case.

## Semgrep: `mcp` 1.29.0 and `wcmatch` 8.5.2

| Advisory | Severity | Affects | Finding |
|---|---|---|---|
| GHSA-qx49-fqc8-xw99 | High | OAuth login of an MCP client | Confirmed not reachable: `mcp.client.auth` is not even loaded |
| GHSA-5h93-6whr-6q8j, GHSA-rwrf-2pqf-9j8j | Moderate | MCP clients | Confirmed not reachable: no client is created |
| GHSA-84m7-p3x7-pcfv, GHSA-w4fh-qvv9-3v23 | Moderate | MCP servers over HTTP | Confirmed not reachable: no server is created |
| GHSA-53pm-wgxf-c6qf, GHSA-5fhc-4v76-7q52 | Moderate | matching file names against patterns | Confirmed not reachable with today's rules: none has a `paths` filter, and the matcher was not called. A rule with `paths` changes that |

`semgrep scan` does import `mcp` when it starts, because Semgrep's command line registers `semgrep mcp`. Only definitions run. UAG never runs `semgrep mcp`; do not run it from this installation. Semgrep pins `mcp` exactly and keeps `wcmatch` below 9, so neither can be upgraded separately.

Unassessed: the compiled `semgrep-core` and its libraries, which these databases do not cover.

## Conftest: Go modules, 31 advisories

| Finding | Number | Which |
|---|---|---|
| Confirmed not reachable | 7 | affected function not in the binary |
| Ruled out by isolation | 13 | HTTP, HTTP/2, TLS and certificates |
| Unassessed | 10 | High: GO-2026-6608, GO-2026-6810 (go-jose), GO-2026-6865 (compress), GO-2026-7037. Others: GO-2026-6599, -6600, -6812, -6813, -6974, -7039 |
| Reachable, mitigated in the adapter | 1 | GO-2026-7038, above |

## Gitleaks: Go modules, 81 advisories

| Finding | Number | Which |
|---|---|---|
| Confirmed not reachable | 46 | affected function not in the binary, among them every SSH advisory of `x/crypto`, seven of them rated Critical |
| Ruled out by isolation | 20 | HTTP, HTTP/2, TLS, name lookup and certificates |
| Unassessed | 14 | High: GO-2026-4341, GO-2026-4977 and -4986 (mail addresses), GO-2026-5972, GO-2026-6088, GO-2026-6608, GO-2026-6865, GO-2026-7037. Others: GO-2025-3922 (xz), GO-2026-4869, -5039, -6218, -6888, -7039 |
| Reachable, without effect | 1 | GO-2026-4601 (High), `url.Parse` accepts some invalid addresses: its only input was the path of the throwaway clone, which the adapter sets |

Six of the HTTP advisories for each binary list a function that did run: at start-up the program registers a handler or copies a transport setting. No server was started and no connection made, so they are counted under isolation.

## Limits

- "Ruled out by isolation" depends on the network namespace. The adapter checks before each run that it holds only a loopback interface. Where it cannot be made, the run is `BLOCKED` and no tool starts, and a report that does not say `"network": "none"` supports no claim.
- The traces were made before the mitigation; it changes no tool, option or advisory result other than GO-2026-7038.
- The traces cover the commands the adapter runs, with these inputs, on Linux x86-64. Another option, such as Gitleaks' archive scanning, needs a new review.
- New advisories appear after this date. Review again before Phase 3B and at every upgrade.
