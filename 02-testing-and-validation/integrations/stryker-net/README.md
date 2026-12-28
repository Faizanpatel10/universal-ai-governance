# TEST-07 Stryker.NET

**Status:** `INTEGRATED` in Phase 2A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2a/record.json`, criterion P2A-AC06.

| | |
|---|---|
| Upstream | [Stryker.NET](https://github.com/stryker-mutator/stryker-net), mutation testing for C# |
| Pin | NuGet `dotnet-stryker` 5.2.0, commit `66294b6cc0c2e924fa03e974d62c09b9ed82c6da` (tag `dotnet-stryker@5.2.0`), by SHA-512 |
| License | Apache-2.0, package authors Richard Werkman, Rouke Broersma. The .NET SDK is MIT, "Copyright (c) .NET Foundation and Contributors" |
| Cost | Free. No account |
| Platform | Upstream: Windows, macOS and Linux, on .NET 10. Tested: Linux x86-64 |
| Network | None needed. Upstream asks `api.nuget.org` for updates unless `--skip-version-check` is given, as it is here; its dashboard reporter and baseline storage are never enabled. The .NET CLI sends telemetry to Microsoft unless `DOTNET_CLI_TELEMETRY_OPTOUT=1`, as it is here. Fetching contacts `builds.dotnet.microsoft.com` and `api.nuget.org` |
| Observed | 2026-12-28 |

## What is integrated

- **An SDK of its own.** Stryker.NET 5.2.0 needs .NET 10. `upstreams.py fetch` unpacks the official SDK 10.0.405 archive into the cache after checking its SHA-512. Nothing is installed in the system, and an SDK that is already there is not used.
- **The tool**, unpacked from its NuGet package after the same check. `dotnet tool install` is not used.
- **NuGet packages** of the sample's test project (xunit 2.9.3, its runner and Microsoft.NET.Test.Sdk), from the committed `packages.lock.json` with `dotnet restore --locked-mode`. `upstreams.py verify` compares the content hash NuGet recorded for each with the lock.
- **The adapter** `test_integrity.py mutate`: Stryker.NET's JSON report, judged by the project's policy. Stryker.NET exits 0 with survivors unless a threshold is set; the adapter exits 1.

## Findings

- `fee > Cap ? Cap : fee` against `fee >= Cap ? Cap : fee` is an equivalent mutant: they differ only when the fee equals the cap (day 23), and both then give `35.00`. With the cap written `35m` they were equal in value only, because C# keeps the number of decimals and printed `35.00` or `35`; the sample now says `35.00m`, and both versions gave bit-identical results for every day from -1000 to 2,000,000 and the two extreme values. The sample's profile records that review, and the report shows it as survived and reviewed.
- Stryker.NET ignores a mutant whose block is covered by smaller mutants ("Removed by block already covered filter"). The report counts it as ignored.
- Stryker's own score counts a timeout as detected. This adapter does not.
- On a busy machine, Stryker.NET's default margin of a few seconds reported three mutants as timeouts that the tests normally kill. The run was INCONCLUSIVE, as it should be. The sample's `stryker-config.json` therefore sets `additional-timeout` to 60 seconds. That only gives a test time to finish; an endless loop still times out.
- Stryker.NET crashed once under heavy load with "Could not find build environment": it gives `dotnet --info` only a short time to answer. The adapter sets `DOTNET_INFO_WAIT_TIME` to 60 seconds; a value of 1 millisecond reproduces the crash. A crash is reported as `E_TOOL_FAILED`, never as a result.

## Limits

Only the files listed in the lock are hashed at each run, not the whole SDK. F# and Visual Basic, solutions with several test projects and Microsoft Testing Platform are not supported here.
