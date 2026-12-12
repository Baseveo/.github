# .github

Default community health files of the [Baseveo organization](https://github.com/Baseveo). GitHub shows them in every repository of the organization that has no file of the same kind.

- [CONTRIBUTING.md](CONTRIBUTING.md): how to contribute, how issues describe the work, commit sign-off (DCO), pull requests
- [SECURITY.md](SECURITY.md): how to report a vulnerability
- [.github/PULL_REQUEST_TEMPLATE.md](.github/PULL_REQUEST_TEMPLATE.md): pull request description
- [.github/ISSUE_TEMPLATE/](.github/ISSUE_TEMPLATE/): bug report and task forms, and links for features and vulnerabilities
- [profile/README.md](profile/README.md): public overview shown on the organization's page

It also holds the workflows every repository runs:

- [.github/workflows/add-to-project.yml](.github/workflows/add-to-project.yml) adds opened and reopened issues to [Baseveo](https://github.com/orgs/Baseveo/projects/1). Copy it to each repository. Install the private GitHub App with read access to issues and write access to organization projects. Set the Actions variable `PROJECT_APP_CLIENT_ID` and secret `PROJECT_APP_PRIVATE_KEY` in each repository, including when rotating the key. GitHub Free limits organization secrets and variables to public repositories.
- [.github/workflows/dco.yml](.github/workflows/dco.yml): fails a pull request with a commit that is not signed off; copied as is in every repository
- [.github/workflows/reusable-security.yml](.github/workflows/reusable-security.yml): security checks (govulncheck, pnpm audit, gitleaks, zizmor), called by each repository's `security.yml` pinned to a commit SHA of this repository. Repositories reach it because this repository's Actions access setting allows the organization's repositories

The [full-stack workflow](.github/workflows/reusable-e2e.yml) is called at a pinned SHA by the SDK, CLI, Studio and six services. It checks out the calling revision, downloads the other eight repositories at their main revisions and runs the SDK's `pnpm test:e2e`. During the initial rollout only, the last SDK revision without that command selects the first commit that provides it. Review the revision list in the job summary. Fork and Dependabot pull requests are excluded while sources are private.

For private sources, create a fine-grained token owned by Baseveo with Contents read-only for exactly baseveo-js, baseveo-cli, baseveo-studio, baseveo-gateway, baseveo-auth, baseveo-rest, baseveo-realtime, baseveo-storage and baseveo-meta. Set `BASEVEO_SOURCE_READ_TOKEN` as an Actions secret in each of these nine repositories. Rotate it by updating all nine secrets, checking the manual runs and revoking the old token. Only the download step receives it.

This repository must stay public: GitHub only reads default community files from a public `.github` repository.

## License

Apache-2.0, see [LICENSE](LICENSE).
