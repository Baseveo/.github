# Contributing to Baseveo

Baseveo is developed in the open, one repository per service. These rules apply to every repository of the [Baseveo organization](https://github.com/Baseveo), unless a repository has its own `CONTRIBUTING.md`. Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

Rédigez les titres et les descriptions des issues en français, y compris les critères de validation et les consignes de test. Conservez les commandes, les identifiants, le code et les messages d’erreur à l’identique.

Use French for issue titles and descriptions in every repository. Write discussions, pull requests and commit messages in English.

## Ways to contribute

| You want to | Go to |
| --- | --- |
| Report a bug | An issue in the repository concerned, using the bug report form |
| Propose a feature or a change of behavior | A discussion in [Baseveo discussions](https://github.com/orgs/Baseveo/discussions), before any code |
| Fix a bug or a typo | A pull request, linked to its issue when there is one |
| Report a security vulnerability | Never a public issue: follow [SECURITY.md](SECURITY.md) |

## Before you write code

- Search the existing issues and discussions first.
- A new feature, or any change to a public API, a protocol, a security mechanism or the set of services, starts with a discussion. A maintainer confirms the direction before a pull request is opened. A pull request for such a change without that agreement is closed.
- An issue labeled `needs-decision` is waiting for a design decision by the maintainers, and one labeled `needs-details` is not described well enough yet: do not start on either.
- Small fixes (bugs, documentation, tests) need no discussion.

## Issues

Issues are the only place where work is described and tracked: there is no other to-do list, roadmap file or design document to read first. A discussion or a review that leads to work ends in an issue that says everything needed to do it.

- **Agreed work uses the Tâche form.** It has the sections a contributor needs to code without asking: why, the decision taken when there was a choice (the options, the one chosen and why), the expected behavior (routes, parameters, responses, errors, configuration), acceptance criteria that tests can check, implementation notes, tests and documentation to write, what is out of scope, and what it depends on.
- **An issue is ready when every section is filled in.** Until then it carries `needs-details`. When a choice is still open, it carries `needs-decision`, and the choice is made and written in the issue's Décision section before any code.
- **One issue is one pull request.** Larger work is split into sub-issues; work that spans repositories has a parent issue with one sub-issue per repository.
- **The milestone says when**: public alpha, public beta, 1.0.0 (stable), or `Post-1.0` for later. There is no other priority.
- **Labels**: `bug`, `enhancement`, `documentation`, `security` (permissions, secrets, information leaks), `breaking` (changes a published API or protocol), `needs-decision`, `needs-details`, `good first issue`.
- **The organization's Project** shows the issues of every repository on one board: Todo, In progress, Done. A pull request that closes its issue moves it to Done.
- **What an issue decided stays true in the code and its documentation**: when the work is merged, the README describes the behavior, and code comments explain the reasons that are not obvious. The issue stays as the record of why.

## Development

Each repository's `README.md` explains how to build, test and run it, and its `AGENTS.md` lists its structure and the rules not to break. Read both before changing a repository.

- Go repositories: `make check` runs lint, unit tests and the build. Integration tests need a throwaway Postgres 18; the repository's README gives the command.
- TypeScript repositories (`baseveo-js`, `baseveo-studio`): `pnpm install && pnpm check`.
- Add or update tests for the behavior you change. A bug fix comes with a test that fails without the fix.

## Commits

### Message format

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix(scope):`, `docs:`, `test:`, `refactor:`, `chore:`. The body explains why the change is needed, not only what it does.

### Sign-off (Developer Certificate of Origin)

Every commit must be signed off. A pull request with a commit that is not signed off cannot be merged: the `dco` check fails.

Signing off means adding this line at the end of the commit message, with the same name and email as the commit's author:

```
Signed-off-by: Your Name <you@example.com>
```

`git commit -s` adds it for you. With it, you certify the [Developer Certificate of Origin 1.1](https://developercertificate.org/): that you wrote the change, or otherwise have the right to submit it under the repository's license. You keep the copyright on your contribution; nothing is assigned to the project.

Bots cannot certify the DCO. Two narrow exceptions apply to pull requests opened by the corresponding bot:

- Dependabot's own dependency updates.
- Baseveo Workflow Pins may submit one GitHub-verified commit from its configured bot ID on a branch of the same repository. The DCO job reconstructs the expected changes from the parent and the shared workflows on main. It rejects any difference beyond the exact SHA updates, including changes to file modes or permissions. The same review and branch protections apply.

The email becomes public in the history. To keep your personal address private, commit with the `noreply` address that GitHub gives you in [your email settings](https://github.com/settings/emails).

Forgot to sign off?

```bash
# The last commit only
git commit --amend --signoff --no-edit
# Every commit of your branch
git rebase --signoff origin/main
git push --force-with-lease
```

### Tools and AI assistants

You may use any tool, including AI assistants, to write a contribution. You remain its author: you must understand every line you submit, have checked that it works, and have the right to submit it.

Only a person can sign off. A commit whose only `Signed-off-by` line names a tool or a bot fails the `dco` check. You may credit a tool with a `Co-authored-by:` line, in addition to your own sign-off.

## Pull requests

- One topic per pull request. Unrelated changes go in separate pull requests.
- Link the issue in the description with `Closes #123`.
- Say what you ran to check the change (`make check`, an integration test, a manual test).
- Label a change that breaks a public API or protocol `breaking`, or ask a maintainer to.
- Every required check must pass: `dco`, `security / security` and the repository's own jobs, such as `check` and `integration`. GitHub lists them on the pull request.
- A maintainer reviews the pull request. Answer review comments with new commits, then tidy your branch before it is merged: each of its commits lands on `main` as it is, so each one must have a proper message, be signed off and pass the checks on its own.

### Merging

Pull requests are merged without a merge commit and without squashing, so that `main` keeps a straight history made of the commits as their authors wrote them.

A maintainer merges with **Rebase and merge** on GitHub, without ticking the box that bypasses the rules, once:

- another maintainer than the author of the last push has approved it, and every review thread is resolved. A new push cancels the approval;
- every required check is green;
- the branch is rebased on `main`, if GitHub reports a conflict.

GitHub rewrites each commit: it gets a new hash and GitHub as committer. Its author, message and `Signed-off-by` lines stay.

**Emergencies.** A maintainer may bypass the rules, or push to `main`, only to repair a broken `main`, fix a security problem or unblock a release. They write the reason, the commit and what was skipped in the pull request, or in an issue for a direct push. For a security problem that is not public yet, they write it in the private advisory instead. Another maintainer then reviews the change and records the review in the same place.

## License

Every Baseveo repository is licensed under [Apache-2.0](LICENSE). As section 5 of the license states, a contribution you submit is licensed under the same terms, without any additional agreement.
