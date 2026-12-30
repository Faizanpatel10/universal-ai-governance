# Vulnerability exceptions

One exception is approved. It is in `supply_chain.exceptions` of [`uag-profile.json`](../../uag-profile.json); this page explains it. Only the owner can approve one.

## CVE-2026-115563 in `mcp` 1.29.0, until 2027-03-30

Approved by the owner on 2026-12-30, for this advisory, version and use only.

| | |
|---|---|
| Advisory | GHSA-qx49-fqc8-xw99, High. The OAuth login of an MCP client could send credentials to an authorization server chosen by the MCP server |
| Affected | `mcp` 1.9.1 to 1.29.1 and 2.0.0 to 2.1.1; fixed in 1.30.0 and 2.2.0. Upstream says that servers and clients over standard input are not affected |
| Supported fix | None. Semgrep 1.190.0 is the newest release and requires exactly `mcp==1.29.0`. Forcing another version was tried in a copy and rejected by the owner, because Semgrep declares it incompatible |

**Why it does not apply here.** The affected code is in `mcp.client.auth`. An import trace of `semgrep scan` shows 84 modules of `mcp`, and not that one. The same trace shows it when it is imported on purpose. No MCP client is created, and there are no credentials to send.

**What the exception is tied to.** Each line is checked by a program; if one does not hold, the finding fails again.

| Limit | Checked by |
|---|---|
| This advisory, this lock file, `mcp` in version 1.29.0 | `supply_chain_results.py` compares all four |
| Only `semgrep scan` can be started | `enforce.py` refuses every other Semgrep command. Each scan that uses the exception tries four of them (`semgrep-scan-only`) |
| No network | Each such scan starts a program as `enforce.py` starts Semgrep and reads which interfaces it sees (`no-network`) |
| The affected module is not loaded | `verify_phase3b.py` repeats the import trace, with its control |
| Until 2027-03-30 | On that day the entry is refused, and the check fails |
| Still needed | An entry that matches nothing fails, so it cannot outlive an upgrade of Semgrep |

**What remains.** The vulnerable file is installed. Whoever starts `semgrep mcp` or an MCP client from this installation by hand is outside these limits. The trace covers the pinned version and one scan with one rule.

## Not excepted: the PostgreSQL image

`postgres@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325` had 33 High or Critical findings. The owner decided on 2026-12-30 to replace the image instead of accepting them; see [IMAGES.md](IMAGES.md).
