"""Verify independent release attestations. No cloud API or project credentials."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

IMAGES = {"baseveo-" + name for name in "auth gateway meta realtime rest storage studio".split()}
PLATFORM = IMAGES | {"baseveo-cli", "baseveo-infra"}
REPOSITORIES = {"platform": PLATFORM, "sdk": {"baseveo-js"}, "go": {"baseveo-go"},
                "postgres": {"baseveo-infra"}}
BASE = {"ci", "security", "dependencies", "review", "contracts"}
PREVIEW = {"ssr-review", "functions-review"}
SUPPLY = {"sbom", "provenance", "signatures"}
STABLE = {
    "platform": SUPPLY | PREVIEW | {
        "ssr", "functions", "isolation", "load", "endurance-24h", "resilience",
        "migrations", "restore", "observability", "documentation", "sdk-integration",
        "profiles", "audit", "tokens", "realtime", "storage", "numeric", "rollback",
    },
    "sdk": SUPPLY | {"types", "exports", "browser", "server", "integration", "ssr"},
    "go": SUPPLY | {"consumers", "migrations", "tokens", "vendoring"},
    "postgres": SUPPLY | {"amd64", "arm64", "reproducibility", "licenses", "extensions",
                         "migrations", "restore", "cli-parity"},
}
NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = rf"v{NUMBER}\.{NUMBER}\.{NUMBER}(?:-(?:rc|beta)\.{NUMBER})?"
DIGEST = r"[0-9a-f]{64}"
COMMIT = r"[0-9a-f]{40}"
NAMESPACE = "baseveo-release-v1"
# Versions before 1.0 need no signed authorization: see verify_early.
EARLY = "baseveo-early-release-v1"
EARLY_WORKFLOWS = {".github/workflows/check.yml", ".github/workflows/security.yml"}
PLATFORMS = ("darwin_amd64", "darwin_arm64", "linux_amd64", "linux_arm64", "windows_amd64.exe")
LIMITS = {
    "security": {"critical": 0, "high": 0},
    "tokens": {"bytes": 7936, "usual_bytes": 6144, "p95_us": 2000, "p99_us": 5000},
    "ssr": {"p95_us": 10000, "p99_us": 25000, "revocation_ms": 5000, "socket_ms": 5000},
    "functions": {
        "warm_p50_us": 5000, "warm_p95_us": 15000, "warm_p99_us": 30000,
        "cold_p50_us": 100000, "cold_p95_us": 300000, "cold_p99_us": 500000,
        "auth_p50_us": 10000, "auth_p95_us": 25000, "auth_p99_us": 50000,
        "recovery_ms": 5000, "propagation_ms": 5000, "rollback_ms": 10000,
        "internal_errors_ppm": 999,
    },
}
MINIMUMS = {
    "endurance-24h": {"seconds": 86400},
    "functions": {"successful_rps": 500, "seconds": 3600, "concurrent": 100},
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON key")
    return result


def measurements(name):
    return LIMITS.get(name, {}) | MINIMUMS.get(name, {})


def validate_check(name, check, issued):
    fields(check, {"result", "sha256", "completed", "metrics"}, name)
    require(check["result"] == "success" and re.fullmatch(DIGEST, check["sha256"]),
            f"failed or unverified control: {name}")
    completed = check["completed"]
    require(type(completed) is int and issued - 7 * 86400 <= completed <= issued,
            f"invalid evidence date: {name}")
    metrics = check["metrics"]
    fields(metrics, set(measurements(name)), f"{name} metric")
    for metric, value in metrics.items():
        require(type(value) is int and value >= 0, f"invalid {name} metric: {metric}")
        if metric in LIMITS.get(name, {}):
            require(value <= LIMITS[name][metric], f"limit exceeded: {name}.{metric}")
        else:
            require(value >= MINIMUMS[name][metric], f"below minimum: {name}.{metric}")


def fields(value, expected, context):
    require(type(value) is dict, f"invalid {context}")
    missing = expected - value.keys()
    require(not missing, f"missing {context}: {', '.join(sorted(missing))}")
    require(value.keys() == expected, f"unexpected {context}")


def required(channel, version):
    require(channel in REPOSITORIES and re.fullmatch(VERSION, version), "unsupported channel or version")
    candidate = "-" in version
    if channel != "platform":
        checks = BASE | STABLE[channel]
    else:
        checks = BASE | (PREVIEW if candidate else STABLE[channel])
    artifacts = {
        "platform": set() if candidate else IMAGES | {"cli", "studio-package", "sdk", "ssr",
                                                      "baseveo-functions", "postgres"},
        "sdk": {"sdk"}, "postgres": {"postgres"}, "go": set(),
    }
    return checks, artifacts[channel]


def is_early(channel, version):
    required(channel, version)
    return channel in ("platform", "sdk") and version.startswith("v0.")


def read(path):
    response = subprocess.run(["gh", "api", "--hostname", "github.com", f"repos/Baseveo/{path}"],
                              capture_output=True, timeout=30)
    require(response.returncode == 0, f"cannot read {path}")
    return json.loads(response.stdout)


def verify_early(repository, commit):
    """Accept a commit of main, merged through a pull request, whose checks on main passed."""
    require(re.fullmatch(COMMIT, commit), "invalid commit")
    require(read(f"{repository}/compare/main...{commit}")["status"] in ("identical", "behind"),
            f"{repository}: commit is not on main")
    require(any(pull["merged_at"] and pull["base"]["ref"] == "main"
                for pull in read(f"{repository}/commits/{commit}/pulls")),
            f"{repository}: commit did not come through a merged pull request")
    # Only the runs of the push to main: those of the release tag, this one included, share its commit.
    page = read(f"{repository}/actions/runs?head_sha={commit}&event=push&branch=main&per_page=100")
    runs = page["workflow_runs"]
    require(page["total_count"] == len(runs), f"{repository}: incomplete list of checks")
    missing = EARLY_WORKFLOWS - {run["path"] for run in runs}
    require(not missing, f"{repository}: no run on main of {', '.join(sorted(missing))}")
    for run in runs:
        require(run["conclusion"] == "success", f"{repository}: {run['path']} did not pass on main")


def verify_signatures(envelope, keys):
    fields(envelope, {"payload", "qualification", "review"}, "signature envelope")
    payload = envelope["payload"].encode()
    identities = set()
    with tempfile.TemporaryDirectory() as directory:
        for role in ("qualification", "review"):
            key = keys[role].strip()
            require(re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}", key),
                    f"invalid or missing {role} public key")
            identities.add(base64.b64decode(key.split()[1], validate=True))
            require(len(identities) == (1 if role == "qualification" else 2),
                    "qualification and review require different keys")
            signers = Path(directory, "signers")
            signature = Path(directory, "signature")
            signers.write_text(f"{role} {key}\n")
            signature.write_text(envelope[role])
            result = subprocess.run(
                ["ssh-keygen", "-Y", "verify", "-f", str(signers), "-I", role,
                 "-n", NAMESPACE, "-s", str(signature)], input=payload,
                capture_output=True, timeout=10)
            require(result.returncode == 0, f"invalid {role} signature")
    return json.loads(payload, object_pairs_hook=unique)


def validate(record, channel, version, commits, now):
    checks, artifacts = required(channel, version)
    fields(record, {"schema", "channel", "version", "issued", "expires", "commits",
                    "candidate", "checks", "artifacts"}, "manifest")
    require(record["schema"] == NAMESPACE and record["channel"] == channel
            and record["version"] == version, "wrong policy, channel or version")
    issued, expires = record["issued"], record["expires"]
    require(type(issued) is int and type(expires) is int and issued <= now < expires
            and expires - issued <= 86400, "future, expired or overlong authorization")
    candidate = record["candidate"]
    require(re.fullmatch(VERSION, candidate), "invalid candidate")
    if channel == "platform" and "-" not in version:
        require(candidate.startswith(version + "-rc."), "wrong platform release candidate")
    elif channel != "sdk":
        require(candidate == version, "candidate mismatch")
    fields(record["commits"], REPOSITORIES[channel], "repository")
    require(commits and commits.items() <= record["commits"].items(), "unapproved revision")
    for revision in record["commits"].values():
        require(re.fullmatch(COMMIT, revision), "invalid commit")
    fields(record["checks"], checks, "check")
    for name in sorted(checks):
        validate_check(name, record["checks"][name], issued)
    fields(record["artifacts"], artifacts, "artifact")
    for name, digest in record["artifacts"].items():
        require(re.fullmatch(DIGEST, digest), f"invalid artifact digest: {name}")


def sha256(path):
    require(path.is_file() and not path.is_symlink(), "invalid artifact file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def verify_files(record, path):
    if path.is_dir():
        expected = {f"baseveo_{record['version']}_{suffix}" for suffix in PLATFORMS}
        require({item.name for item in path.iterdir()} == expected | {"SHA256SUMS"},
                "unexpected CLI distribution")
        sums = path / "SHA256SUMS"
        if record["schema"] != EARLY:
            require(sha256(sums) == record["artifacts"]["cli"], "unqualified CLI checksums")
        lines = sums.read_text().splitlines()
        require(len(lines) == len(expected) and set(lines) ==
                {f"{sha256(path / name)}  {name}" for name in expected}, "CLI binary mismatch")
    elif record["schema"] != EARLY:
        name = "sdk" if record["channel"] == "sdk" else "studio-package"
        require(sha256(path) == record["artifacts"][name], "unqualified package archive")


def fetch(channel, version):
    # Read the live authorization again on retries and between publication stages.
    response = subprocess.run(
        ["gh", "api", "--hostname", "github.com", "-H", "Accept: application/vnd.github.raw+json",
         f"repos/Baseveo/.github/contents/{channel}/{version}.json?ref=release-approvals"],
        capture_output=True, timeout=30)
    require(response.returncode == 0 and 0 < len(response.stdout) <= 131072,
            "approval unavailable, revoked or too large")
    keys = {role: os.environ.get("BASEVEO_" + role.upper() + "_KEY", "")
            for role in ("qualification", "review")}
    return verify_signatures(json.loads(response.stdout, object_pairs_hook=unique), keys)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("channel", choices=REPOSITORIES)
    parser.add_argument("version")
    parser.add_argument("--commit", action="append", default=[])
    parser.add_argument("--files", type=Path)
    parser.add_argument("--integration")
    parser.add_argument("--expected")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    checks, artifacts = required(args.channel, args.version)
    early = is_early(args.channel, args.version)
    if early:
        checks, artifacts = dict.fromkeys(EARLY_WORKFLOWS), set()
    if args.describe:
        print(json.dumps({"checks": {name: sorted(measurements(name)) for name in sorted(checks)},
                          "artifacts": sorted(artifacts),
                          "commits": sorted(REPOSITORIES[args.channel])}, indent=2))
        return
    if args.commit:
        commits = unique([entry.split("=") for entry in args.commit])
        fields(commits, REPOSITORIES[args.channel], "local repository")
    else:
        owner, repository = os.environ["GITHUB_REPOSITORY"].split("/")
        # GitHub gives the name in the case the organization has now, and ignores case elsewhere.
        require(owner.lower() == "baseveo", "unexpected repository owner")
        require(os.environ["GITHUB_REF_PROTECTED"] == "true", "unprotected release ref")
        if args.channel in ("platform", "sdk"):
            event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
            require(event["created"] is True and event["deleted"] is False
                    and event["forced"] is False, "expected a newly created release tag")
        ref = "refs/heads/main" if args.channel in ("go", "postgres") else "refs/tags/" + args.version
        require(os.environ["GITHUB_REF"] == ref, "wrong publication ref")
        commits = {repository: os.environ["GITHUB_SHA"]}
    if early:
        record = {"schema": EARLY, "channel": args.channel, "version": args.version,
                  "commits": commits, "candidate": "", "artifacts": {}}
        # The first job of a workflow reads the evidence; the next ones, which hold write tokens
        # and no right to read it, check that they release the same commit.
        if args.commit or args.expected is None:
            for name, commit in commits.items():
                verify_early(name, commit)
    else:
        record = fetch(args.channel, args.version)
        validate(record, args.channel, args.version, commits, time.time())
    fingerprint = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    if args.expected is not None:
        require(fingerprint == args.expected, "authorization changed during release")
    if args.integration is not None:
        # An early SDK is tested against the latest release, which the integration job reports.
        require(re.fullmatch(VERSION, args.integration) if early
                else record["candidate"] == args.integration, "different integration target")
    if args.files and (artifacts or early):
        verify_files(record, args.files)
    if args.commit:
        print(fingerprint)
    else:
        image = "postgres" if args.channel == "postgres" else repository
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print("approval=" + fingerprint, file=output)
            print("candidate=" + record["candidate"], file=output)
            print("digest=" + record["artifacts"].get(image, ""), file=output)
        print(f"Verified {args.channel} {args.version} with {len(checks)} controls ({fingerprint})")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Release refused: {error}")
