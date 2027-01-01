# ENF-15 GitHub Actions Runner

**Status:** `INTEGRATED` in Phase 3B. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3b/record.json`, criterion P3B-AC06. State of that local verification, before the first runs at GitHub: "GitHub has not run anything of this project yet". **This is outdated:** GitHub has run the workflows since 2026-12-30, and P3B-AC16 passed on 2026-12-31.

| | |
|---|---|
| Upstream | [GitHub Actions Runner](https://github.com/actions/runner), the program that executes the jobs of a workflow |
| Pin | release archive `actions-runner-linux-x64-2.339.1.tar.gz`, commit `2c08e0f25a4a47d58d3b7a04f70bb13cd84861e6` (tag `v2.339.1`), SHA-256 `54f810059f43463d2caf9d57fec2fc04fab8f57fd207c6d77be57ff7f07ba11f` |
| Origin | The hash equals the one in the release notes and GitHub's digest of the file. The project publishes no build attestation. The program states the pinned commit itself |
| License | MIT, "Copyright (c) 2019 GitHub" |
| Cost | Free. GitHub-hosted runners are free for public repositories; private ones have a monthly allowance |
| Platform | Upstream: Linux, macOS, Windows. Tested and pinned: Linux x86-64 |
| Network | A registered runner keeps a connection to GitHub. The check here has none |
| Observed | 2026-12-30 |

## What is integrated

1. **The workflows run on GitHub-hosted runners** (`runs-on: ubuntu-24.04`). GitHub installs its own current copy of this program there; the pin does not control that copy.
2. **`scripts/runner_check.py`** runs the pinned program on a throwaway copy, without network, account, token or registration:

```sh
python3 scripts/upstreams.py fetch --cache DIR ENF-15      # network, 230 MB
python3 scripts/runner_check.py run --cache DIR --report records/runner.report.json
```

It checks version and commit, that the listener refuses to start unregistered, and that `Runner.Worker` executes one job that succeeds and one that fails and reports each as such. The worker is genuine. The service it reports to is a **stand-in** on the loopback interface, so this is no evidence that GitHub ran a job.

## Self-hosted runners

Not used, and refused by the workflow rules (`E_WORKFLOW_RUNNER`). This repository is public: anyone may open a pull request, and a self-hosted runner would run its code on the machine and in the network where it stands. GitHub advises against it for public repositories.

A **private** project that needs its own runner should meet all of these. [`deployment.example.sh`](deployment.example.sh) shows the commands. Nothing here runs it.

- A virtual machine made for one job and destroyed afterwards (`--ephemeral`), never a personal computer or a server with other duties.
- No route to private networks, no cloud credentials, no Docker socket of another host, a user without `sudo`.
- A runner group restricted to the repositories and workflows that need it.
- The archive checked against the pinned hash. `--disableupdate` keeps the pinned version, but GitHub stops giving jobs to a version some weeks after a newer one appears, so the pin then has to follow.
- `runners` in `workflow-policies/workflows.rego` changed by an owner to allow the label.

## Limits

- The job message is this project's own, modelled on what the worker of this version accepts. GitHub documents no such interface; a new version may need changes here.
- Downloading actions, containers, artifacts, caches, secrets and cancellation were not exercised.
- The archive bundles Node.js with npm, whose `tar` has known advisories; see [ADVISORIES.md](../ADVISORIES.md).
