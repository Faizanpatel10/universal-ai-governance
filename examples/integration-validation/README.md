# Integration-validation samples

Three small running applications that show real end-to-end, integration and API contract tests. They are demonstrations, not production code and not real services.

| Folder | Requirement | Application | Tool |
|---|---|---|---|
| `web/` | SEATS-1: reserve seats until none is left | A page and its Node.js server | Playwright with a real browser |
| `service/` | STOCK-1: stock that is never sold twice | A C# class on PostgreSQL | Testcontainers for .NET with a real server |
| `api/` | QUOTE-1: price a delivery by weight | A Python HTTP API and its `openapi.json` | Schemathesis |

Each has the requirement and what it needs as evidence (`requirements.json`), its capability, tool and policy (`uag-profile.json`), a recorded run (`records/`) and a completion claim (`claims/`):

```sh
python3 scripts/check_completion.py check --project examples/integration-validation/web examples/integration-validation/web/claims/SEATS-1.json --cache DIR
```

`service` and `web` can only be run on a computer with Docker and the pinned browser. CI reports their checks as `LOCAL_ONLY`, `NOT_RUN`, and a changed sample needs a new recorded run: [CI](../../03-independent-enforcement/ci/README.md#checks-that-only-run-locally).

## `variants.json`: deliberate defects

**Nothing in `variants.json` is correct.** Each entry is one edit that `scripts/verify_phase2b.py` makes in a throwaway copy, with the code of the reason for which the real tool must reject the result: a page that shows a stale number, seats or stock sold twice, a server error at the heaviest weight, a container left behind, tests that never open a page or start a container, and others.

Commands, policy and limits: [`02-testing-and-validation/integrations/README.md`](../../02-testing-and-validation/integrations/README.md).
