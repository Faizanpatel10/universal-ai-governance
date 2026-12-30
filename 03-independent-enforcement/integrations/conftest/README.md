# ENF-17 Conftest

**Status:** `INTEGRATED` in Phase 3A. Marking it `VERIFIED` is a separate owner decision. Results: `verification/evidence/phase-3a/record.json`, criterion P3A-AC07.

| | |
|---|---|
| Upstream | [Conftest](https://github.com/open-policy-agent/conftest), policy tests for configuration files, written in Rego |
| Pin | release archive `conftest_0.71.1_Linux_x86_64.tar.gz`, commit `8f7ac015cb51d81992f2ffbe2b0c1451fd05d1c5` (tag `v0.71.1`), SHA-256 `c3f6b2a753bd56e377a1e51a95ae3e057f926f2e9139f7d5b5dfbbaf810f7985`; it embeds Open Policy Agent 1.21.1 |
| License | Apache-2.0, "Copyright (C) 2019 Gareth Rushgrove" |
| Cost | Free. No account |
| Platform | Upstream: Linux, macOS and Windows. Tested and pinned: Linux x86-64 |
| Network | None during a run. `conftest pull` and `push` can fetch and send policies; the adapter uses neither. Fetching contacts `github.com` |
| Observed | 2026-12-29 |

## What is integrated

The policies in `03-independent-enforcement/policies/governance.rego`, evaluated by `scripts/enforce.py` on `uag-profile.json`, `requirements.json`, `claims/`, `records/` and the results of the other two scans in the same run:

| Rule | Code | Rejects |
|---|---|---|
| `deny_invalid_profile` | `E_PROFILE` | unknown schema, more than one workflow, an unknown check, a check left out or switched off without a reason |
| `deny_missing_control` | `E_CONTROL` | secret scan or policies switched off, history not scanned, no static scan although the project has code it covers |
| `deny_missing_evidence` | `E_EVIDENCE` | completion claimed without evidence, a cited record or requirement that does not exist, a mandatory scan without a result |
| `deny_failed_check` | `E_FAILED_CHECK` | completion claimed over a failed command, a mandatory scan that failed (`E_BLOCKED_CHECK` for one that could not be done) |
| `deny_contradiction` | `E_CONTRADICTION` | claims with different statuses, exit 0 over failed or no tests, evidence recorded for another requirement |
| `deny_unauthorized_exception` | `E_EXCEPTION` | an exception without a listed approver, date or reason, or for more than one rule in one file; a skip of a required test |

**Compliance is not proof.** The policies read what files say. A made-up record that says the right things satisfies them; the verifier shows that, and shows `check_completion.py` rejecting it. A record forged with a matching log passes both.

## Findings

- When a built-in function fails, Conftest by default treats the rule as not violated. The adapter passes `--show-builtin-errors`, which makes that an error.
- `successes` in its result counts every value it evaluated, not policy rules. The adapter therefore gives each rule a control document (`rules/policy-control.json`) in every run; a rule that does not reject it blocks the run.
- Exit code 1 means a violation as well as an error. Without a JSON result the adapter reports `BLOCKED`.
- Advisories: a crafted JSON file can stall Conftest (GO-2026-7038, High, not fixed upstream). The adapter checks every document first, refuses such a file and gives Conftest limits on time, memory and output. Do not run Conftest directly on files from others. This and the other advisories: [ADVISORIES.md](../ADVISORIES.md).

## Limits

- An approver is a name in the same file. Conftest cannot tell who wrote it; only a protected review can.
