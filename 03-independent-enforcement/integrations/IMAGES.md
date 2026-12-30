# Container images from Chainguard

| Used by | Image | Contents |
|---|---|---|
| Testcontainers sample (TEST-12) | `cgr.dev/chainguard/postgres@sha256:9d61bccf8e7292b5070963cef86789c34e0e0528fb8979fdc2e83a3a41ccb9d9` | PostgreSQL 19.0 on Wolfi |
| act (ENF-16) | `cgr.dev/chainguard/python@sha256:c6925a0e006d1af22d2aef250d0dc6720b0d58c183860c2f34ab67c5887e24fb` | Python 3.15.3 (a build of the maintenance branch of 2026-12-25), a shell, Git and a compiler, on Wolfi |

Both replaced a Docker Official Image on 2026-12-30. Those had 33 and 5 High or Critical findings, and no official variant had fewer. Trivy finds nothing at these severities in the new ones. Trivy relies on the publisher's own package and advisory data for such an image, so this says less than it seems.

## Origin, checked on 2026-12-30 with cosign 3.1.7

- The signature over each digest is valid, is in the public transparency log, and names the workflow `release.yaml` on the branch `main` of Chainguard's GitHub repository `chainguard-images/images`. The command below requires exactly that identity.
- The linux/amd64 image of each has a signed SLSA provenance and a signed bill of materials from the same workflow.
- Without an account and with empty Docker settings, both were downloaded by digest twice: once with every layer compared with its hash, once with `docker pull` after the local copy was removed.

```sh
HOST=github.com
cosign verify --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity "https://$HOST/chainguard-images/images/.github/workflows/release.yaml@refs/heads/main" IMAGE
```

`HOST` is a variable only because these documents may link to no GitHub repository outside the approved upstreams.

UAG does not install cosign and does not repeat this check. What it repeats is the digest: Docker refuses other content.

## Pins

- The lock names a digest and no tag. `upstreams.py fetch` pulls exactly that, or fails. Nothing falls back to `latest`, and the tests never pull.
- **Will the digest stay available?** Chainguard publishes only the newest build free of charge, under the tags `latest` and `latest-dev`, and promises nothing about older digests. All 51 older digests of these two images that were found in public repositories could still be read without an account, the oldest from 2023. That is an observation, not a guarantee. If a digest disappears, the checks that need it are `BLOCKED`.
- There is no free image for one PostgreSQL version. The next pin may be the next major version.

## Licenses and terms

This is the implementing agent's reading on 2026-12-30, not legal advice.

- **The software** in both images is under open-source licenses, by the signed bills of materials: among others PostgreSQL's (listed there as BSD-3-Clause), PSF-2.0, MIT, Apache-2.0, LGPL and GPL. No Wolfi package in them has a proprietary or unknown license. One, `PQC-RFC-10024`, names the IETF's own terms.
- **The images** are, in Chainguard's documentation, "free to use for everyone" and need no login. The page of the PostgreSQL image lists it as free.
- **UAG does not redistribute them.** It names a digest, and each user downloads from Chainguard.
- **Whoever downloads accepts Chainguard's [Terms of Use](https://www.chainguard.dev/legal/terms-of-use)** (version of 2026-11-05). Read them. Notable points:
  - The general license is for personal, non-commercial use, "except as otherwise permitted by the specific open-source licenses accompanying downloaded container images" (2.3). For a company that exception is what matters.
  - No warranty, no service level, and content can be removed without notice (5.5, 5.6, 10).
  - Chainguard may name its users in publicity unless they opt out (3.5).
  - Users must be 18 or older and not in countries under a United States embargo (1.1, 7.2). Disputes go to arbitration (9).
- Someone who does not accept these terms can put another image into the lock, the sample and the profile, and has to deal with that image's findings.
