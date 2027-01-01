# Making a release

Only the repository owner releases. An agent prepares and reports; it does not commit, push, merge, tag or publish without approval.

A release of this framework is a tagged commit of `main` and a GitHub release that points to it. There is no package to build or upload: users clone the repository.

## Before

- `python3 -I -S scripts/ci.py runtime` needs Docker and the pinned browser.
- Check dates that end: the dependency exception in [EXCEPTIONS.md](../03-independent-enforcement/integrations/EXCEPTIONS.md), and the age of Trivy's database.
- [CHANGELOG.md](../CHANGELOG.md) and [LIMITATIONS.md](LIMITATIONS.md) say what is true of this release.

## Checks, on exactly the commit to be released

In a clean full clone of that commit, `C`, with `B` a clean clone of the revision it is compared with:

```sh
python3 -I -S scripts/validate_inventory.py
python3 -I -S scripts/agent_instructions.py check
python3 -I -S scripts/upstreams.py fetch --cache DIR
python3 -I -S scripts/upstreams.py verify --cache DIR
python3 -I -S scripts/upstreams.py vendored --cache DIR
python3 -m unittest discover -s tests -v
python3 -I -S scripts/fault_inject.py
python3 -I -S B/scripts/ci.py run     --base B --candidate C --cache DIR --results OUT
python3 -I -S C/scripts/ci.py runtime --base C --candidate C --cache DIR --results OUT-runtime
```

**A commit is not ready for release unless `ci.py runtime` printed `PASS` for exactly that commit.** A merge makes a new commit: run it again there. In CI these checks are `LOCAL_ONLY`, `NOT_RUN`; never report them as passed there.

## Publish

1. Merge through a pull request, and read what GitHub reports for it.
2. Run `ci.py runtime` on the merged commit.
3. Switch on private vulnerability reporting for the repository, so that [SECURITY.md](../SECURITY.md) has its private route.
4. Tag that commit, push the tag, and create a GitHub release marked **pre-release**. Put the entry of the changelog and a link to the limitations into its notes.

Do not describe a preview as certified, audited or verified. While findings of an audit are open, say so in the notes.

## Earlier evidence

The records in `verification/evidence/` describe the merges of their phases. On a later commit their `--check` reports them stale, which is correct. Check one in a clean clone of its merge, as [verification](../verification/README.md) describes. A release does not rewrite them.
