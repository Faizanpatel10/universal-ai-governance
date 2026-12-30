# TEST-12 Testcontainers for .NET

**Status:** `INTEGRATED` in Phase 2B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-2b/record.json`, criterion P2B-AC07, with the first image, PostgreSQL 17.12. With the present one: `verification/evidence/remediation-2026-12-30/record.json`.

| | |
|---|---|
| Upstream | [Testcontainers for .NET](https://github.com/testcontainers/testcontainers-dotnet), disposable service containers for tests |
| Pin | NuGet `Testcontainers` 4.17.0, commit `5edbe99a009d1d3bafaeec4ff4f45b85745b291f` (tag `4.17.0`), with every dependency by content hash in the sample's `packages.lock.json` |
| Service image | `cgr.dev/chainguard/postgres@sha256:9d61bccf8e7292b5070963cef86789c34e0e0528fb8979fdc2e83a3a41ccb9d9` (PostgreSQL 19.0, published by Chainguard) |
| License | MIT, "Copyright (c) 2019 - 2026 Andre Hofmeister and other authors". The image: PostgreSQL License, and Wolfi packages under their own licenses; downloading it means accepting [Chainguard's terms](../../../03-independent-enforcement/integrations/IMAGES.md) |
| Cost | Free. No account. Testcontainers Cloud is a paid service and is not used |
| Platform | Upstream: .NET 8 to 10 and .NET Standard 2.0, with a Docker-compatible daemon. Tested: Linux x86-64, .NET 10, a local Docker Engine |
| Network | The tests need the host's loopback interface, where Docker publishes the ports, so a run is **not** isolated from the network. Fetching contacts `api.nuget.org` and `cgr.dev` |
| Observed | 2026-12-28; with the present image 2026-12-30 |

## What is integrated

- **The packages**, restored in locked mode into the cache with the .NET SDK pinned for TEST-07.
- **The service image**, pulled by digest into the local Docker daemon, which moves no tag. The tests never pull: `PullPolicy.Never`, and a missing image is `BLOCKED`.
- **The adapter** `live_validation.py containers`: runs `dotnet test`, reads its TRX report, and asks the Docker daemon itself what happened. `docker events` and `docker inspect` give the image, the library version, readiness checks, ports, mounts and removal, so a test that only claims to use a container is noticed.

## What a project's tests must do

- Give each container the label `uag.run` with the value of the environment variable `UAG_RUN`. A container without it is not seen, and the run then fails for lack of one.
- Name images by digest, as in the profile's `containers.images`.
- Publish ports on 127.0.0.1. The library's default is every interface; the sample shows how to change it.

## Safety

- **No resource reaper.** Testcontainers normally starts Ryuk, a container that mounts the Docker socket and so controls the host's Docker. The adapter sets `TESTCONTAINERS_RYUK_DISABLED=true` and does the cleanup itself: whatever still carries the run's label afterwards is removed with its volumes, and the run fails. A volume that existed before the run is never removed.
- A container that is privileged, uses the host's network, processes or devices, has an added capability, or mounts a host directory or a volume that existed before the run fails the run. That is noticed after the container was created, not prevented.
- Only a local Docker socket is accepted. A remote `DOCKER_HOST` is refused.
- Access to the Docker socket amounts to root on the machine. The project's tests get it, so run only tests you trust.

## Limits

- One service (PostgreSQL) and one test project were tested. Podman, rootless Docker, Docker Desktop, Windows containers and Testcontainers for other languages were not.
- If the adapter itself is killed, nothing removes its containers. `docker ps --all --filter label=uag.run` lists them.
- The first image, `postgres:17-alpine`, had 33 High or Critical findings and was replaced on 2026-12-30 with the owner's authorization. The test that asks the server for its version expects 19 since then. The sample's records with PostgreSQL 17 are kept beside the new ones.
