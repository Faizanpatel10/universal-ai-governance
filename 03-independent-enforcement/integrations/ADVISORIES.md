# Dependency advisories of the integrated tools

First reviewed on 2026-12-29, again on 2026-12-30 for Phase 3B: the 24 findings that were unassessed, the four new tools and the images. Sources: OSV, the Go vulnerability database of 2026-12-16 and Trivy's database of 2026-12-30. No newer release of Conftest, Semgrep or Gitleaks existed on either day. For pre-commit's locked packages no advisory was known.

**Nothing at High or Critical severity is open** in what the check `dependencies` scans, by the database of 2026-12-30. One finding is excepted, not fixed: `mcp` in Semgrep; see [EXCEPTIONS.md](EXCEPTIONS.md).

**One High advisory concerns code that Conftest runs on project files: GO-2026-7038.** It is a denial of service, not a way to pass a check. The adapter now refuses the input that triggers it. That is a mitigation in this repository, **not a fix**: the pinned Conftest is still vulnerable.

## Words used here

- **Confirmed not reachable**: the affected function is not in the pinned binary, or the traced command loads the package without calling the affected part and nothing in UAG's configuration can lead there.
- **Ruled out by isolation**: the function is in the binary but needs a network peer or a running server. The adapter starts none and gives the tools only the loopback interface.
- **Unassessed**: the function is in the binary and handles data formats. No traced run entered it. That is an observation, not proof.
- **No call path**: added on 2026-12-30. The call graph of the pinned source has no path from the program to the affected function, by `govulncheck`.
- **Not on the path UAG uses**: a call path exists, but only through a feature the adapter does not use. Decided by reading that path.
- **Reachable**: a traced run entered it.

Method: the names of affected functions were compared with the function tables of the two Go binaries. Then the unmodified adapter ran on a copy of this repository and on a hostile sample (archives in several formats, mail-like commit messages, odd JSON), with breakpoints on every affected function in the pinned binaries and a call trace in Semgrep's Python process.

## Reachable, mitigated: GO-2026-7038 (CVE-2026-97050, High), Conftest

Go 1.27.1's `encoding/json` builds an error for every number that does not fit, each with the full path to it. The policies read `uag-profile.json`, `requirements.json`, `claims/*.json` and `records/*.json` of the checked project, so whoever writes those files controls the input.

Measured with the pinned binary: a file of 160 kB with one long key and 10,000 numbers `1e999` took 9.5 seconds, a valid file of that size 0.05 seconds. Time grows with the path length times the number of errors; memory stayed below 100 MB.

- Before the mitigation a run could be slowed down for up to 600 seconds per call, and then ended `BLOCKED`.
- Fixed in Go 1.27.5. **No Conftest release is built with it**: 0.71.1, built with Go 1.27.1, was still the newest on 2026-12-30. The pin therefore stays. When a fixed release appears, pin it; the limits below stay useful.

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
- Conftest runs for at most 60 seconds, with 1 GiB of memory and 8 MiB of output. Semgrep and Gitleaks have 600 seconds and 256 MiB per written file, and since Phase 3B limits on memory; see below.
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

`semgrep scan` does import `mcp` when it starts, because Semgrep's command line registers `semgrep mcp`. Only definitions run. UAG never runs `semgrep mcp`; do not run it from this installation. Semgrep pins `mcp` exactly and keeps `wcmatch` below 9, so no supported upgrade exists. The trace was repeated on 2026-12-30 with the same result: 84 modules of `mcp` load, `mcp.client.auth` does not.

Unassessed: the compiled `semgrep-core` and its libraries, which these databases do not cover.

## Conftest: Go modules, 31 advisories

| Finding | Number | Which |
|---|---|---|
| Confirmed not reachable | 7 | affected function not in the binary |
| Ruled out by isolation | 13 | HTTP, HTTP/2, TLS and certificates |
| Unassessed until 2026-12-30 | 10 | next table |
| Reachable, mitigated in the adapter | 1 | GO-2026-7038, above |

| Advisory | Severity | Finding of 2026-12-30 |
|---|---|---|
| GO-2026-6810, go-jose, RSA keys | High | No call path |
| GO-2026-7037, media types in HTTP headers | High | No call path |
| GO-2026-6608, MIME headers | High | Not on the path UAG uses: only through network connections (gRPC, HTTP), of which there are none |
| GO-2026-6865, `compress`, panic | High | Not on the path UAG uses: only when a ZIP archive with Zstandard is read. The adapter passes JSON and YAML files. A panic would end the run `BLOCKED` |
| GO-2026-6812, GO-2026-6813, go-jose | not High | No call path |
| GO-2026-7039, multipart headers | not High | No call path |
| GO-2026-6599, GO-2026-6600, `html/template` | not High | Not on the path UAG uses: only when CUE writes a debugging graph. No HTML is produced |
| GO-2026-6974, OpenTelemetry limits | not High | Not on the path UAG uses: only inside HTTP clients |

Since Phase 3B Conftest also reads the candidate's workflow files, as YAML. No advisory is known for its YAML modules. The files are limited to 1 MiB each, and the limits on time, memory and output apply. An alias bomb, 200,000 levels of nesting and 60,000 jobs were tried: each ended refused or `BLOCKED` within 11 seconds.

## Gitleaks: Go modules, 81 advisories

| Finding | Number | Which |
|---|---|---|
| Confirmed not reachable | 46 | affected function not in the binary, among them every SSH advisory of `x/crypto`, seven of them rated Critical |
| Ruled out by isolation | 20 | HTTP, HTTP/2, TLS, name lookup and certificates |
| Unassessed until 2026-12-30 | 14 | next table |
| Reachable, without effect | 1 | GO-2026-4601 (High), `url.Parse` accepts some invalid addresses: its only input was the path of the throwaway clone, which the adapter sets |

| Advisory | Severity | Finding of 2026-12-30 |
|---|---|---|
| GO-2026-6088 | High | No call path |
| GO-2026-4341, GO-2026-7037 | High | Not on the path UAG uses: only through the diagnostics web server, which is never switched on |
| GO-2026-4977, GO-2026-4986, GO-2026-6608 | High | Not on the path UAG uses: only the parser for commits sent by mail. It starts when a commit header begins with `From `; `git log` begins every one with `commit ` and indents messages. Hostile messages were tried: nothing reached it, and the planted secrets were found |
| GO-2026-5972 | High | Not on the path UAG uses: parsing certificates of a network peer |
| GO-2026-6865 | High | Not on the path UAG uses: the graph reaches it only through a general interface for reading data. Archives are scanned with `--max-archive-depth`, which is 0 and not set |
| GO-2026-6218 | not High | No call path |
| GO-2026-7039 | not High | As GO-2026-4341 |
| GO-2026-4869 | not High | Not on the path UAG uses: only when archives are extracted |
| GO-2025-3922, GO-2026-5039, GO-2026-6888 | not High | As GO-2026-6865 |

**None of the 24 is fixed.** Both binaries still contain the affected code; the finding is that UAG's commands do not lead there. No upstream release fixes them, so nothing could be upgraded.

Six of the HTTP advisories for each binary list a function that did run: at start-up the program registers a handler or copies a transport setting. No server was started and no connection made, so they are counted under isolation.

## Limits on memory

| Tool | Per process | Observed on this repository |
|---|---|---|
| Conftest | 1 GiB | 0.1 GiB |
| Gitleaks, Trivy | 2 GiB | 0.1 GiB (Gitleaks) |
| Semgrep | 1 GiB for one rule on one file, applied by Semgrep; 6 GiB of address space as a backstop | 0.14 GiB used, 3 GiB reserved at start |
| Promptfoo | 4 GiB of address space | not measured |

A tool that reaches its limit gives no result: the run is `BLOCKED`, never a pass. Semgrep reports its own limit as an error, which blocks as well.

## The tools of Phase 3B

| Tool | Finding |
|---|---|
| Actions Runner 2.339.1 | No open advisory for the runner itself. Trivy reports 39 findings in what it bundles, 23 of them High, mostly `tar` 7.5.22 inside npm of the bundled Node.js. The check here never starts npm. On GitHub-hosted machines GitHub maintains its own copy |
| Act 0.2.99 | Of the 13 advisories in its repository 12 are fixed in 0.2.99 or earlier. The other (GHSA-jm9r-836x-3vhh, Moderate) says that act's own workflows use actions by movable tags, a risk for how releases are built; the attestation of the pinned release names the expected workflow. Several concerned a project's `.actrc`, which the adapter leaves out. Its Go modules have 9 findings, 5 of them High. They concern HTTP, HTTP/2, TLS and OpenPGP; act runs without network and without its artifact and cache servers |
| Trivy 0.77.0 | Not affected by CVE-2026-33634. Its Go modules have 15 findings, 6 of them High. GO-2026-7038 is among them, and here it **is on the path**: Trivy reads JSON lock files of the project. A crafted file can cost time and memory up to the limits (600 seconds, 2 GiB) and then ends `BLOCKED`. The others concern HTTP and TLS, and Trivy scans without network. No newer release existed |
| Promptfoo 0.128.0 | `npm audit` found nothing in the installed packages |

The Go findings of act and Trivy were read from the binaries, not from a call graph.

## What Trivy reports for this repository

Severity High and Critical, on 2026-12-30, with one database. A later run may show others. **One exception is approved:** [EXCEPTIONS.md](EXCEPTIONS.md).

| Where | Before | Now | What was done |
|---|---|---|---|
| OpenSpec runtime (GOV-06) | 21 High in `tar` 7.5.24, 20 of them fixed in 8.0.0 and one in 8.0.2 | 0 | Upgraded to 2.5.0, which locks `tar` 8.2.3. Nothing is left at any severity |
| Python image for act (ENF-16) | 5 High: BusyBox (3), SQLite, `setuptools` | 0 | Replaced by Chainguard's image. For both images see [IMAGES.md](IMAGES.md) |
| Semgrep 1.190.0 runtime (ENF-18) | 1 High in `mcp` 1.29.0 | 1 High | **Not fixed.** Excepted by the owner until 2027-03-30, for this advisory, version and use only |
| PostgreSQL image (TEST-12) | 1 Critical and 29 High in the Go library of `gosu`, 3 High in BusyBox | 0 | Replaced by Chainguard's PostgreSQL 19 |
| StrykerJS sample | not assessed: no lock file | 0 | Lock file added |

Earlier versions of this page said 20 High in `tar`. That was a counting error; the number is 21.

The results are in `verification/evidence/remediation-2026-12-30/record.json`.

Moderate findings, among them those of StrykerJS and Semgrep's other packages, are counted in each report and do not fail it.

**Not assessed:** the Chromium build that Playwright uses (one program without package data; its npm packages show nothing), Semgrep's compiled core, and the libraries inside the .NET SDK. None of these is called clean.

## Limits

- "No call path" comes from a call graph that covers ordinary calls; reflection and assembly are not followed.
- "Ruled out by isolation" depends on the network namespace. The adapter checks before each run that it holds only a loopback interface. Where it cannot be made, the run is `BLOCKED` and no tool starts, and a report that does not say `"network": "none"` supports no claim.
- The traces were made before the mitigation; it changes no tool, option or advisory result other than GO-2026-7038.
- The traces cover the commands the adapter runs, with these inputs, on Linux x86-64. Another option, such as Gitleaks' archive scanning, needs a new review. The traces of 2026-12-29 were not repeated for Phase 3B.
- New advisories appear after this date. Review again at every upgrade, and when `dependencies` reports something new.
