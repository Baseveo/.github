# Security policy

## Reporting a vulnerability

Do not report a vulnerability in a public issue, discussion or pull request.

Report it privately on GitHub, in the repository concerned: open its **Security** tab, then **Report a vulnerability**. Only the maintainers see the report. If you do not know which repository is affected, choose the one closest to the problem; the maintainers will move it.

Include, as far as you can:

- the affected repository, version or commit;
- what an attacker can do, and under which conditions;
- the steps to reproduce, or a proof of concept;
- any fix or mitigation you would suggest.

## What happens next

- A maintainer acknowledges the report within 5 business days.
- The maintainers confirm the vulnerability, prepare a fix in a private fork and publish it in a new release.
- A GitHub security advisory then describes the vulnerability and the fixed version, and credits you unless you prefer otherwise.

Please do not disclose the vulnerability before the advisory is published.

## Supported versions

Baseveo has not reached 1.0. Security fixes go into the next release only: upgrade to the latest version to receive them.

## Scope

In scope: the code of the public repositories of the Baseveo organization (services, CLI, SDK, Studio, shared Go module, Docker Compose deployment).

Out of scope: vulnerabilities in third-party dependencies that are already public (report them upstream), and findings from automated scanners without a demonstrated impact.
