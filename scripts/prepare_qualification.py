"""Assemble an unsigned manifest or verify and wrap two detached signatures."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import qualification as policy


def prepare(subject, reports, now):
    policy.fields(subject, {"channel", "version", "candidate", "commits", "artifacts"}, "subject")
    channel, version = subject["channel"], subject["version"]
    checks, _ = policy.required(channel, version)
    record = dict(subject, schema=policy.NAMESPACE, issued=now, expires=now + 86400, checks={})
    for name in sorted(checks):
        path = reports / (name + ".json")
        content = path.read_bytes()
        report = json.loads(content, object_pairs_hook=policy.unique)
        policy.fields(report, {"name", "subject", "result", "completed", "metrics"}, "control report")
        policy.require(report["name"] == name and report["subject"] == subject,
                       f"report for a different control or build: {name}")
        record["checks"][name] = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "result": report["result"], "completed": report["completed"], "metrics": report["metrics"],
        }
    policy.validate(record, channel, version, subject["commits"], now)
    return record


def wrap(payload, signatures, now):
    envelope = dict(payload=payload, **signatures)
    keys = {role: os.environ[f"BASEVEO_{role.upper()}_KEY"] for role in signatures}
    record = policy.verify_signatures(envelope, keys)
    policy.validate(record, record["channel"], record["version"], record["commits"], now)
    return envelope


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("subject", type=Path)
    build.add_argument("reports", type=Path)
    package = commands.add_parser("wrap")
    package.add_argument("manifest", type=Path)
    package.add_argument("qualification", type=Path)
    package.add_argument("review", type=Path)
    args = parser.parse_args()
    now = int(time.time())
    if args.command == "prepare":
        subject = json.loads(args.subject.read_bytes(), object_pairs_hook=policy.unique)
        result = prepare(subject, args.reports, now)
    else:
        signatures = {"qualification": args.qualification.read_text(), "review": args.review.read_text()}
        result = wrap(args.manifest.read_bytes().decode(), signatures, now)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as error:
        sys.exit(f"Cannot prepare qualification: {error}")
