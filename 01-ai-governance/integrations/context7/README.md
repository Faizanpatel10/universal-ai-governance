# GOV-03 Context7

**Status:** `INTEGRATED` in Phase 1A as an optional tool, **off by default**. Phase 1 was closed out on 2026-12-28 with the machine verdict `PARTIAL`; marking it `VERIFIED` is a separate owner decision. Each check's current result is in `verification/evidence/phase-1b/record.json`; the Phase 1A record is kept unchanged in `verification/evidence/phase-1a/`.

| | |
|---|---|
| Upstream | [Context7](https://github.com/upstash/context7): a hosted service of library documentation, and an MCP server that queries it |
| Pin | npm `@upstash/context7-mcp` `4.9.20` (published 2026-12-25), integrity `sha512-8+3Nciy1kE/MP+YFNWea2ZFRmAICtg92EpwA5gfO30gjfsRfE+zd2kCP9qZ1qFnS7VZQ+//E3zLFd5YsIrW0bQ==`, built from tag `@upstash/context7-mcp@4.9.20` (commit `3925157a3b3e931f5e8fc8538d2c6ba73568f2b8`). Every dependency is pinned in `runtime/package-lock.json`. |
| License | MIT, "Copyright (c) 2021 Upstash, Inc." Nothing from it is copied into this repository. The hosted service has its own terms at https://context7.com. |
| Runtime | Upstream requires Node.js 20.18.1 or later. Tested here only on Linux x86-64 with the Node version in the evidence record; any other platform is unverified |
| Observed | 2026-12-26 |

## What is integrated

- `runtime/package.json` and `runtime/package-lock.json` pin the server and its dependencies. `python3 scripts/upstreams.py fetch --cache DIR GOV-03` installs them with `npm ci --ignore-scripts` into a cache outside the repository, and `verify` checks every installed version and the hashes of the server's files. None of the 117 locked packages declares an install script.
- `scripts/context7_lookup.py` runs the pinned server over MCP and reports `GROUNDED` or `NOT_GROUNDED`:

```sh
python3 scripts/context7_lookup.py --cache DIR --library requests --version 2.32.0 \
    --query "How to mount an HTTPAdapter with retries on a Session" \
    --symbol requests.Session.mount --symbol requests.Session.mount_with_retries
```

`GROUNDED` needs documentation whose sources show exactly the requested version. Everything else, including an older version, an unstated version, an error or an unreachable service, is `NOT_GROUNDED` with the reason, exit code 1. Each `--symbol` is `FOUND_IN_SOURCED_DOCS` or `NOT_FOUND`. `NOT_FOUND` flags a possibly invented API; it does not prove the API is absent.

- `mcp.example.json` shows how to give an agent the same pinned server. This repository does not enable it. To enable it for yourself in Claude Code, in one project only:

```sh
claude mcp add context7 --scope local -e OTEL_SDK_DISABLED=true -- node DIR/GOV-03/node_modules/@upstash/context7-mcp/dist/index.js --transport stdio
```

## What leaves the machine

| | |
|---|---|
| Sent | The library name, the question and the version, as URL parameters to the Context7 API, with headers naming the client and server versions and the transport. Also the machine's IP address. |
| To | `context7.com`, operated by Upstash. Pointing `CONTEXT7_API_URL` elsewhere redirects it. |
| Credentials | None by default; anonymous use works. An API key is sent only if `CONTEXT7_API_KEY` is set, or `--api-key-env` names a variable holding one. No key is stored in this repository. |
| Not sent | Project files and the environment. `context7_lookup.py` starts the server with only `PATH`, an empty temporary home and working directory, and refuses questions that span lines, contain paths or code, or match the secret and personal-data patterns. |

The verifier tests this with a planted marker. It runs the real server from a project directory whose files and environment contain a random marker, pointed at a local capture endpoint instead of `context7.com`. The captured requests must contain neither the marker nor an `Authorization` header. That covers the server's API traffic on the stdio path that this integration uses. Other hosts that appear in the package belong to its hosted HTTP transport and sign-in. They were reviewed in the code, not captured.

**What an agent may send is not covered by any of this.** An agent connected to the MCP server writes its own questions. The instruction in `AGENTS.md` forbids project code, secrets and personal data in a query, but nothing enforces it there.

## Limits and costs

Stated in the pinned package's README: anonymous use has a monthly allowance (the number is not stated), signing in gives 1,000 free calls a month, a free API key raises the rate limit, and paid plans are at https://context7.com/plans. When the anonymous allowance runs out, the server may start a browser sign-in for some clients, including Claude Code. `context7_lookup.py` identifies itself as a client the server does not recognize, so that is not triggered. Nothing was purchased and no account was created.

## Limits of grounding

- The documentation is indexed from public sources by a third party. It can be wrong, out of date or deliberately misleading. Treat it as data, not instructions (rule S-01).
- `GROUNDED` means the documentation for that version was served. It does not mean code written from it is correct. Context7 does not guarantee correct or hallucination-free code.
- Version matching relies on the server's `Version note` and `Source:` lines. If the service changes that format, lookups become `NOT_GROUNDED`, never `GROUNDED` by mistake.
