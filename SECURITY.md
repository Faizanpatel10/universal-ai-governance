# Security policy

Universal AI Governance is a **public preview**. It has had no completed independent security review, and it is not certified. Read [the known limitations](docs/LIMITATIONS.md) before relying on it.

## Reporting a vulnerability

1. Open the repository's **Security** tab and choose **Report a vulnerability**. The report is then private.
2. If that button is not there, private reporting is not switched on. Open an issue that asks only for a private way to reach the maintainer. **Put no details into a public issue.**

Please give the commit, the platform, the command and the smallest files that reproduce it. There is one maintainer, and no response time is promised.

## Supported versions

Only the newest preview and the `main` branch. No older state receives fixes.

## What counts

For example:

- files of a checked project that make a check print `PASS`, `ACCEPTED`, `VALID` or `TRACED` for work that should fail;
- the installer writing outside the project, following a link, or replacing a file without approval;
- a secret or personal data appearing in a report, a record or a log;
- a gate or verdict opening that should stay closed;
- a tool being fetched or run without its pinned hash being checked.

These are **already known** and documented, not new findings: the tests of a project decide what passing means; whoever can edit the project or the framework can change the answer; no branch protection is active; the start of Python can be subverted by variables set before it, as [described](docs/GETTING_STARTED.md#start-it-with--i--s). A way around them that goes further than described is welcome.

## Dependencies

The pinned tools have known advisories, one of them excepted until 2027-03-30. See [ADVISORIES.md](03-independent-enforcement/integrations/ADVISORIES.md) and [EXCEPTIONS.md](03-independent-enforcement/integrations/EXCEPTIONS.md). Report a defect of an upstream tool to that project; tell us too if the way it is used here makes it worse.
