# Proposed protection of `main`

**Nothing here is active.** On 2026-12-30 GitHub reported no branch protection and no ruleset for this repository. Activating it is the owner's decision. On 2026-12-31 the owner decided that it is an **optional future configuration**: no second account, GitHub App or other infrastructure is set up for it, and P3B-AC17 stays `NOT_RUN`. Until it is active, the checks report but block no merge.

## The proposal

| File | Purpose |
|---|---|
| [`ruleset.proposed.json`](ruleset.proposed.json) | the ruleset, as GitHub's API takes it |
| [`CODEOWNERS.proposed`](CODEOWNERS.proposed) | whose approval a change to policies, workflows, scripts and tests needs |

| Requirement | Rule |
|---|---|
| Changes only through pull requests | `pull_request` |
| Successful governance checks | `required_status_checks`: `uag/verdict` and `checks / gate`, accepted only from GitHub Actions (app 15368) |
| Result for the exact revision | a status belongs to one commit; `strict` also demands an up-to-date branch |
| No direct push, force push or deletion | `pull_request`, `non_fast_forward`, `deletion` |
| Review, again after every push | one approval, `dismiss_stale_reviews_on_push`, `require_last_push_approval` |
| Control over policies, workflows and enforcement | `require_code_owner_review` with `CODEOWNERS`, and the gate's own `E_NOT_APPROVED` |
| No bypass | `bypass_actors` is empty, so it also binds administrators |

## What GitHub allows here

Read on 2026-12-30 through the API, without changing anything:

- The repository is public and belongs to a **personal account**. Rulesets are available. Required workflows, which GitHub would take from a protected place, exist only for organizations.
- There is **one collaborator**, the owner, who is an administrator. GitHub does not let anyone approve their own pull request. With the rules above, **the owner could not merge a pull request opened from their own account**.
- Actions is enabled for all actions, without requiring pinned commits. The default token is read-only and cannot approve pull requests. First-time contributors need approval to run workflows.
- There is no self-hosted runner, secret or environment.

## What the owner has to decide

1. **A second identity for the agent.** Pull requests should come from an account, or a GitHub App, that is not an administrator. It works from a fork, or with write access at most. Then the owner can review and approve, and the agent cannot change the rules.
2. **The agent's credentials.** Today the `gh` command on the owner's computer is logged in as the owner, with rights to change settings and workflows. An agent that uses it **can switch off any protection**, delete a ruleset or approve in the owner's name. No ruleset helps against that. Log the agent's environment out, or give it a token limited to contents and pull requests.
3. **Forks rather than branches.** Who can push a branch to this repository can also push a workflow with `statuses: write` and set `uag/verdict`. It would come from the same app 15368. A fork's token is read-only and cannot. The other required check, `checks / gate`, has the same weakness. The code owner review remains as the second barrier.

An administrator can always change a ruleset. For a personal account GitHub offers nothing above that; an organization with a separate administrator would.

## Order of activation

1. Review and merge Phase 3B by hand. It cannot be judged by a policy that is not on `main` yet.
2. Decide on the findings that keep `dependencies` closed; see [ADVISORIES.md](../integrations/ADVISORIES.md). Otherwise nothing can be merged afterwards.
3. Open a test pull request from the second identity. Check that `checks / gate` and `uag/verdict` appear, on that commit. Then open one with a planted violation and check that both fail.
4. Copy `CODEOWNERS.proposed` to `.github/CODEOWNERS`.
5. Activate, and read it back:

```sh
gh api --method POST repos/Faizanpatel10/universal-ai-governance/rulesets --input 03-independent-enforcement/ci/ruleset.proposed.json
gh api repos/Faizanpatel10/universal-ai-governance/rules/branches/main
```

6. Optional, in Settings → Actions: allow only GitHub's own actions and require pinned commits.
7. Run `python3 scripts/verify_phase3b.py`. Its criteria P3B-AC16 and P3B-AC17 read GitHub's API. P3B-AC16 (GitHub ran the workflows) has passed; P3B-AC17 stays `NOT_RUN` until this is done, which the owner has deferred.
