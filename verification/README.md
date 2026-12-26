# Verification and evidence

## Layout

| Path | Contents |
|---|---|
| `acceptance/phase-0.json` | Phase 0 criteria, each naming the check that decides it |
| `evidence/phase-0/record.json` | Machine-generated results of the last run |
| `evidence/phase-0/logs/` | Sanitized command output |
| `evidence/phase-0/upstream-snapshot.json` | What GitHub reported about the 21 upstreams, with a timestamp |

## Phase record

Each result holds the requirement and task id, status, command, exit code, start time, details (including test counts and problems) and the log path. The record also holds the commit, a digest of the working tree excluding `verification/evidence/phase-0/`, tool versions, hashes of the artifacts, the state (`pre-commit` or `committed`), scope, limitations and `human_approval`, which the verifier always leaves empty.

### Before and after a commit

A record cannot contain the id of the commit that will include it, so it is tied to content. It names the commit it was made on and the digest of the files that were verified. It belongs to the current `HEAD` in two cases only:

- `HEAD` is the commit the record was made on, and the working tree still has the recorded digest.
- `HEAD` builds on that commit, its committed files give the recorded digest, and the evidence on disk is the evidence committed there.

So evidence made before a commit stays usable once exactly those files are committed, and in a full clone or after a merge that leaves the content unchanged. Any other change makes it stale. After an approved commit, `--state committed` reruns every criterion. The default state still fails as soon as a commit exists, so an unapproved commit is noticed.

### What `--check` does

It writes nothing and reports the record as unusable if any of these holds:

- the files, the commit or the criteria do not match, as above;
- the upstream snapshot or one of the three logs is missing, unlisted or altered;
- a result is not `PASS`, or is `PASS` with listed problems or a contradictory exit code;
- the unit test or fault injection log does not support the recorded counts, or the tests defined in `tests/` are not the number that ran;
- a check that depends only on files and history does not pass when repeated.

It does not rerun the unit tests or fault injection, and it does not contact GitHub. Files that Git ignores are not covered.

If the output or details of a check match a secret pattern, the check fails and the matched content is withheld from the log and the record.

## Secret scanning

The built-in scan covers the working tree, the index and every commit on a local ref, using a short pattern list. It is not comprehensive.

`--gitleaks PATH` also runs Gitleaks 8.30.1 (Linux x86-64) over the same files and the full history. The verifier runs only a binary whose SHA-256 it has pinned, first confirms that it finds a planted token, disables its network access where the system allows, and records redacted results under `secret_scan`. Without the option the record says `NOT_RUN`.

## Upstream evidence records

A registry entry may claim a status above `INVENTORIED`, or a verification result, only if `evidence` lists repository-relative JSON files such as:

```json
{
  "subject": "TEST-08",
  "supports": "CONFIGURED",
  "command": "the command that was run",
  "commit": "the full id of the commit that was verified",
  "timestamp": "2026-01-01T00:00:00Z",
  "exit_code": 0,
  "status": "PASS"
}
```

Statuses are steps: `RESEARCHED`, `PLANNED`, `CONFIGURED`, `INTEGRATED`, `VERIFIED`. An entry needs a `PASS` record whose `supports` names each step up to the one it claims. From `RESEARCHED` on, every assessment field needs a recorded finding under `assessment`. `BLOCKED` and `NOT_APPLICABLE` need a `status_reason`. In Phase 0 no entry may be above `INVENTORIED`.

`commit` must be a full commit id and `timestamp` an ISO 8601 date and time. A success claim may cite only `PASS` records. This is the minimum the validator accepts. Phases 1 to 3 should add tool version, test counts, scope and limitations, and generate these records from a runner.

## What this does not establish

- The verifier and the code under test share an author. This is not independent verification.
- Records are ordinary files. Anyone with write access can forge them, and the digest can be recomputed. They are not tamper-proof.
- An invented evidence record in the right format is accepted by the validator. Only an independent runner can rule that out.
- Wording digests show that a rule or criterion changed. They do not show that it is right, or that anyone follows it.
- No finding from a secret scanner is not proof that there is no secret.

An independent path is planned for Phase 3: CI running from a protected branch, owner review required for changes to the verifier, criteria, required inventory and workflows, and evidence produced by CI for a specific commit.
