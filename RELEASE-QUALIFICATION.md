# Release qualification

## Before 1.0

Versions `v0.x.y` of the platform and of the SDK, pre-releases included, need no signed authorization. A release goes out when:

1. **The commit is ready**: it is on `main`, came through a merged pull request, and every workflow of its push to `main` passed, `check` and `security` at least. The first job of each release workflow reads this from GitHub and refuses the tag otherwise; the next jobs check that they release the same commit. `scripts/release.sh` checks it before each tag.
2. **The `core` team tags it**: the tag rulesets let nobody else create a version tag, and nobody move or delete one.
3. **An owner approves the publication**: the publishing jobs run in the `release` environment (`npm` for the SDK), which must have required reviewers. This is a setting of each repository, which the workflows cannot check: without it, the tag alone publishes.

Images are built from the tag, not promoted from a qualified digest. The SDK is tested against the latest Baseveo release, named in its release notes.

The PostgreSQL image, and every version from `v1.0.0-beta.1` and `v1.0.0-rc.1` on, follow the rest of this page. `is_early` in `scripts/qualification.py` draws the line.

## From 1.0

A protected authorization applies to one channel, version, candidate, set of commits and set of artifacts. Every distribution job reads it again immediately before publication and compares it with the first job's fingerprint. The coordinated release script also checks it before the dry run completes, before every tag and before editing CLI release notes. The authorization expires after at most 24 hours. Individual checks must have completed within seven days before signing.

## Activate before the first qualified release

1. Merge the verifier into Baseveo/.github first. The workflows fetch its Git blob by object ID and verify SHA-256 before execution. For updates, run `git hash-object scripts/qualification.py` and `sha256sum scripts/qualification.py`, update both pins together in every caller and review the resulting changes. Keep the blob reachable. Run `python3 -B scripts/check_release_workflows.py` with PyYAML and all sibling checkouts to audit the pins, dependency graph and publication steps.
2. Protect main, release workflow files, the verifier, its pins and the orphan branch `release-approvals` in Baseveo/.github. Require review by release owners. Allow only the approval service to add an authorization once per channel and version. Limit removal to incident responders. Disallow replacement, force pushes and branch deletion. Treat all authorization fields as public. Retain private reports and keys outside this repository.
3. Restrict creation of matching version tags to the approved release identity. Deny updates and deletions separately, including for the creator. Enforce the reviewed main commit policy before granting tag creation. Protect the release environment in all repositories and the npm environment in baseveo-js. Require independent reviewers, prevent self-review and restrict allowed refs to protected release tags or protected main for manual workflows. Restrict package, GitHub Release and registry writes to authorized jobs. Remove alternative publishing credentials. A workflow triggered by a tag cannot prevent creation of the tag itself or protect an older revision lacking that workflow.
4. Configure two distinct Ed25519 public keys as organization Actions variables `BASEVEO_QUALIFICATION_KEY` and `BASEVEO_REVIEW_KEY`, each containing only `ssh-ed25519 BASE64` without a comment. Export the same trusted values for the local coordinator and wrap command. Keep signing keys with separate custodians, outside publishing jobs. Limit changes to trust variables and forbid repository and environment overrides. Rotate a compromised key and revoke its approvals before continuing.
5. The built-in token reads the policy and approval files, which are public.
6. Rehearse with disposable repositories and registries before enabling real credentials. Verify tag restrictions, revocation between jobs, direct tag attempts, workflow reruns and rejection on API errors. Test with hosted operations unavailable. No public workflow needs hosted infrastructure, onboarding, billing, a private project board or a Cloud credential.

## Build the authorization

Use Python 3.10+, OpenSSH with SSH signatures, GitHub CLI and Bash. Use versions such as `v1.2.3`, `v1.2.3-beta.1` or `v1.2.3-rc.1`. The policy prints the exact required repositories, artifact names, checks and metric keys for each combination.

```bash
python3 scripts/qualification.py platform v1.2.3 --describe
python3 scripts/qualification.py platform v1.2.3-rc.1 --describe
python3 scripts/qualification.py sdk v1.2.3 --describe
python3 scripts/qualification.py postgres v1.2.3 --describe
```

Create a subject JSON object with exactly five fields.

| Field | Value |
|---|---|
| channel | platform, sdk or postgres |
| version | Exact version including v |
| candidate | Corresponding vX.Y.Z-rc.N for a stable platform, tested platform tag for sdk, otherwise the version itself |
| commits | Repository names mapped to full lowercase 40-character commit IDs |
| artifacts | Named lowercase SHA-256 values without a prefix, or an empty object when the policy lists none |

Platform pre-releases require CI, security, dependency, contract, independent review, SSR review and Functions review before producing candidate artifacts. Final performance and recovery measurements can then run. Stable platform versions, including patches, require the entire stable matrix. The npm channel and PostgreSQL image have their own matrices for every version.

- Stage the exact stable Linux amd64 and arm64 OCI indexes by digest in their destination GHCR repositories before granting approval. Include the intended stable version at build time. Test those bytes and record the index digests. Stable publication promotes the index without rebuilding it. An RC image reporting an RC version cannot substitute for a stable build. The independent PostgreSQL workflow promotes from `ghcr.io/baseveo/baseveo-postgres`.
- For the CLI, build with the target version and record the SHA-256 of SHA256SUMS as `cli`. Use the same clean commit, toolchain and flags. The verifier checks the five named binaries and refuses extra files. Use the SHA-256 of each packed tarball for `sdk`, `ssr` and `studio-package`. Match the workflow's build and npm pack commands. A changed byte requires a new qualification.
- The stable platform also requires the qualified Functions and PostgreSQL index digests and SDK and SSR archive digests. These are inputs to the integration evidence. No npm publication or hosted rollout is required first. Missing deliverables must block the stable release. Add the Functions repository to the coordinated list and its own workflow when it exists.

Have the trusted test systems export one redacted JSON summary per check into an isolated directory, named `<check>.json`. Each object contains exactly `name`, the complete `subject` object, `result` equal to `success`, `completed` as Unix seconds and `metrics` as an object. Use an empty object for checks without numeric limits. Values are nonnegative integers. Units are in the metric names. Use worst-case values across required profiles, round error rates up to whole parts per million and report the minimum sustained successful throughput. See LIMITS and MINIMUMS in the verifier.

The qualification signer must verify trusted run identities, all required jobs and architectures, absence of skipped checks, source and artifact provenance, unresolved findings, reopened blockers and the raw measurements. Preserve raw reports, run IDs and summaries indexed by their hashes for review. The verifier checks signed summaries and numerical limits. It does not execute the benchmark suites or query issue state. Revoke authorization on a reopened blocker or withdrawn approval.

```bash
python3 scripts/prepare_qualification.py prepare subject.json reports > manifest.json
```

Each custodian independently verifies the same manifest and reports. The qualification service signs the exact bytes with its own key. The reviewer repeats this on a separate machine with the review key. Preserve the final newline.

```bash
ssh-keygen -Y sign -f "$SIGNING_KEY" -n baseveo-release-v1 < manifest.json > "$ROLE.sig"
```

After receiving qualification.sig and review.sig, verify and assemble the file locally.

```bash
python3 scripts/prepare_qualification.py wrap manifest.json qualification.sig review.sig > authorization.json
```

Submit the envelope through the protected approval process as `<channel>/<version>.json` on release-approvals. Never commit signing material or raw reports. The coordinator uses scripts/release.sh for platform tags. The SDK uses its own protected tag after qualification. Run the Infra release-postgres workflow manually on protected main with the approved version.

## Recovery

Revoke by removing the active envelope and cancelling in-flight jobs. An already started external write cannot be undone by this check. Inspect existing tags, assets, package versions and registry digests before any retry. Re-run a failed job only with unchanged approved inputs, valid approval and no conflicting output. Never move a tag or overwrite a published version. After a partial coordinated publication, a changed input, an expired approval or an uncertain external write, stop, record the affected versions, qualify a new patch and restart the full procedure. Check current registry state before updating latest.

Run `python3 -B -m unittest discover -s scripts`, `python3 -B scripts/qualification_integration.py`, `bash -n scripts/release.sh` and `bash actions/release-notes/release-notes.test.sh` from this repository for offline checks.

`baseveo-go` is not qualified here: it is a library that only Baseveo's own services vendor, released by its own workflow, which a member of the `core` team starts, after its checks pass on main (see `releasing.md` in baseveo-docs). `scripts/qualification.py` still accepts the `go` channel, which no workflow uses any more.
