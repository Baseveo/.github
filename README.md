# .github

Default community health files of the [Baseveo organization](https://github.com/Baseveo). GitHub shows them in every repository of the organization that has no file of the same kind.

- [CONTRIBUTING.md](CONTRIBUTING.md): how to contribute, how issues describe the work, commit sign-off (DCO), pull requests
- [SECURITY.md](SECURITY.md): how to report a vulnerability
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md): expected behavior and how to report a problem
- [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md): pull request description
- [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/): bug report and task forms, and links for features and vulnerabilities
- [profile/README.md](profile/README.md): public overview shown on the organization's page

It also holds the workflows every repository runs:

- [.github/workflows/add-to-project.yml](.github/workflows/add-to-project.yml) adds opened and reopened issues to [Baseveo](https://github.com/orgs/Baseveo/projects/1). Copy it to each repository. Install the private GitHub App with read access to issues and write access to organization projects. Set the Actions variable `PROJECT_APP_CLIENT_ID` and secret `PROJECT_APP_PRIVATE_KEY` in each repository, including when rotating the key. GitHub Free limits organization secrets and variables to public repositories.
- [.github/workflows/dco.yml](.github/workflows/dco.yml): enforces sign-off and the narrow bot exceptions in CONTRIBUTING.md across repositories
- [.github/workflows/reusable-security.yml](.github/workflows/reusable-security.yml): security checks (govulncheck, pnpm audit, gitleaks, zizmor), called by each repository's `security.yml` pinned to a commit SHA of this repository. Repositories reach it because this repository's Actions access setting allows the organization's repositories

Read [Release qualification](RELEASE-QUALIFICATION.md) before creating any distribution tag. Before 1.0, a platform or SDK release needs a commit of main with passing checks, a tag from the core team and an owner's approval. From 1.0, all release channels require independently signed evidence, and a stable release also requires qualified artifacts and the full set of applicable production checks.

The release tools include

- [actions/release-notes/](actions/release-notes/action.yml): publishes the GitHub release of a version tag, with notes built from the Conventional Commits since the previous version: breaking changes (`!` or a `BREAKING CHANGE:` footer), features, bug fixes, performance, documentation, and maintenance folded. Each repository's `release.yml` calls it pinned to a commit SHA, in a job with `contents: write` that checked out the tag with `fetch-depth: 0`. Its tests: `bash actions/release-notes/release-notes.test.sh`.
- [scripts/release.sh](scripts/release.sh): releases a Baseveo version from the sibling checkouts of the ten repositories, in the order of `baseveo-docs/releasing.md`. Start with `scripts/release.sh --dry-run vX.Y.Z` to check the repositories and read the notes, then run it without `--dry-run`, with `--upgrade-notes FILE` for the hand-written sections of the CLI release.

The [full-stack workflow](.github/workflows/reusable-e2e.yml) is called at a pinned SHA by the SDK, CLI, Studio and seven services. It checks out the calling revision, downloads the other nine repositories at their main revisions and runs the SDK's `pnpm test:e2e`. During the initial rollout only, the last SDK revision without that command selects the first commit that provides it. Review the revision list in the job summary. The stack runs on GitHub-hosted Ubuntu runners. Every run, those of forks and Dependabot included, reads the public sibling sources with the caller's read-only GitHub token. External workflows require maintainer approval.

This repository must be public before any other one, and stay public: GitHub only reads default community files from a public `.github` repository, and a public repository cannot call reusable workflows or actions of a private one.

## License

Apache-2.0, see [LICENSE](LICENSE).


## Updating shared workflow pins

When a change to `.github/workflows/reusable-*.yml` reaches main, [Propagate workflow pins](.github/workflows/propagate-pins.yml) checks the consumers in its matrix. Each job gets a short-lived installation token for one repository. It reads workflow files through the API and never runs consumer code.

[The reconciler](scripts/propagate_pins.py) pins each shared workflow to the latest first-parent commit that changed that file on main. It preserves the caller's comments, inputs and permissions. Existing full SHA references on standalone `uses:` lines are in scope. Local actions, tags and release tooling are outside this update.

For each changed repository, the job creates a single GitHub-signed commit and a pull request, then requests native rebase auto-merge. All required checks and human approvals still apply. The branch name depends on the proposed file contents. Repeating the run reuses an open pull request for the same update. A newer revision can supersede an older pending update. Close obsolete pull requests during review.

### Installation and recovery

1. Install the private **Baseveo Workflow Pins** App on the selected consumer repositories with write access to Contents, Pull requests and Workflows. Grant no ruleset bypass. Keep the matrix in sync with the installation.
2. In this repository, restrict the `workflow-pins` environment to the `main` branch. Store the App private key there as `WORKFLOW_PINS_PRIVATE_KEY`. Set the repository variable `WORKFLOW_PINS_CLIENT_ID` to its client ID.
3. In each consumer, enable native auto-merge and rebase merging. Keep required reviews and checks. Copy the DCO workflow and set the Actions variable `WORKFLOW_PINS_BOT_ID` to the numeric user ID of `baseveo-workflow-pins[bot]`. Obtain it with `gh api 'users/baseveo-workflow-pins%5Bbot%5D' --jq .id`. A missing or mismatched ID blocks the exception.
4. Run the workflow manually on main with **apply** unchecked to preview changes. Select **apply** to repair missed updates. Inspect failed matrix entries for a missing installation, an unexpected branch, a denied permission or a disabled merge setting before retrying. The workflow never forces a push or approves its own pull requests.

Run `python3 -B -m unittest discover -s scripts` for offline tests. For a read-only check from a full checkout of main with an authenticated GitHub CLI, run `CONSUMER=baseveo-studio APPLY=false python3 -I scripts/propagate_pins.py`.
