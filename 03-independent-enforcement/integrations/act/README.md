# ENF-16 Act

**Status:** `INTEGRATED` in Phase 3B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3b/record.json`, criterion P3B-AC07.

| | |
|---|---|
| Upstream | [Act](https://github.com/nektos/act), which runs GitHub Actions workflows in local containers |
| Pin | release archive `act_Linux_x86_64.tar.gz` of 0.2.99, commit `9ae6f10002ba61c3af7112d2a2df1458e22d872a` (tag `v0.2.99`), SHA-256 `244abf6b011257ae959be907d618a8243863991020190c9107e151b545e32cdd` |
| Origin | Immutable release; the project's checksums file matches, and its GitHub attestation names this commit and act's own release workflow |
| Image | `cgr.dev/chainguard/python@sha256:c6925a0e006d1af22d2aef250d0dc6720b0d58c183860c2f34ab67c5887e24fb`, Python 3.15 on Wolfi, linux/amd64. Published by Chainguard, not by Docker or the Python project; see *Image* below |
| License | MIT, "Copyright (c) 2019" |
| Cost | Free. No account |
| Platform | Upstream: Linux, macOS and Windows with Docker. Tested: Linux x86-64, Docker 28.5 |
| Network | None: act runs in a network namespace of its own, its containers with `--network none`. Fetching contacts `github.com` and Docker Hub |
| Observed | 2026-12-30 |

## What is integrated

```sh
python3 scripts/upstreams.py fetch --cache DIR ENF-16 ENF-17
python3 scripts/local_ci.py run --project P --workflow .github/workflows/x.yml --require JOB,JOB \
  --cache DIR --report records/act.report.json
```

- A project's `.actrc` is left out, because it could change act's options.
- The workflow must satisfy the [workflow rules](../../ci/README.md#rules-for-workflows) before act starts, so it cannot ask for `container`, `services`, secrets or another runner.
- act's exit code and the result of every job must agree. A job named with `--require` that was skipped or does not exist fails the run.
- Each container is inspected as the Docker daemon created it: no socket, no host directory, no added capability, not privileged, 512 MB of memory, one processor, 256 processes.
- Cleanup removes only containers with this run's label and volumes that came with them. act always leaves a volume for tools, and the container of a failed setup; the report counts them.
- Without a usable local Docker daemon, act or the image, the result is `BLOCKED`.

**Use it only with workflows you trust.** Containers share the kernel of the computer.

## A local run is not CI

No completion claim can cite a run of act: the gate knows no such report. Whoever runs it controls it. It also differs from GitHub:

| | GitHub-hosted | act here |
|---|---|---|
| Machine | fresh virtual machine, Ubuntu 24.04 | container, Wolfi with Python, a shell and Git |
| `permissions`, `concurrency`, `timeout-minutes`, branch protection | enforced | ignored |
| `GITHUB_TOKEN`, reviews, statuses, artifacts | real | none |
| Actions (`uses: owner/name@commit`) | downloaded | not possible without network: `BLOCKED` |
| Reusable workflows, `sudo`, `systemd`, nested namespaces | yes | not available or not tried |
| Shell | `bash` | `sh`, set with `defaults.run.shell` |

This project's own workflows use downloaded actions, so act cannot run them here. Their syntax is checked with `act --validate --strict`.

## Image

Chosen on 2026-12-30, because every Docker Official Image of Python that was tried had High findings (5 to 54) and none had a fixed release. Trivy finds nothing in this one.

Origin, licenses, terms of use and availability: [IMAGES.md](../IMAGES.md). Downloading it means accepting Chainguard's terms.

The Docker Official Image it replaced was `python:3.14-alpine`. Going back means changing one digest in `../upstreams-3b.lock.json` and in the profile, and accepting its findings.

## Findings

- act 0.2.99 fails to set up a container of a Debian-based image with Docker 28.5: `/var/run` is an absolute link there, and Docker refuses to copy through it ("path escapes from parent"). Alpine and Wolfi have a relative link.
- By default act mounts the Docker socket into every job. `--container-daemon-socket -` prevents it, and the adapter verifies it.
- A skipped job leaves no trace in act's log. That is why required jobs must be named.
