# Local enforcement sample

`project/` is a small Python note store that passes Semgrep, Gitleaks and Conftest. It is a demonstration, not production code. It has its requirement (`requirements.json`), its profile (`uag-profile.json`), a recorded run of its tests and of the enforcement checks (`records/`) and a completion claim (`claims/`):

```sh
python3 scripts/check_completion.py check --project examples/local-enforcement/project examples/local-enforcement/project/claims/NOTE-1.json --cache DIR
```

## `variants.json`: deliberate violations

**Nothing in `variants.json` is correct.** Each entry is one violation that `scripts/verify_phase3a.py` makes in a throwaway copy, with the rule or code that must reject it: unsafe code for Semgrep, and profiles, claims and records that break a policy for Conftest. Credentials are never stored here; `@VALUE@` is replaced by a made-up one at run time.

Commands, profile and limits: [`03-independent-enforcement/integrations/README.md`](../../03-independent-enforcement/integrations/README.md).
