"""Audit sibling release workflows offline with PyYAML and Bash."""

import hashlib
from pathlib import Path
import re
import subprocess

import yaml

from qualification import REPOSITORIES, require

VERIFIER = Path(__file__).with_name("qualification.py").resolve()
ROOT = VERIFIER.parents[2]
BLOB = subprocess.check_output(["git", "hash-object", VERIFIER], text=True).strip()
DIGEST = hashlib.sha256(VERIFIER.read_bytes()).hexdigest()


def audit(path, channel):
    workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
    jobs = workflow["jobs"]
    require("authorize" in jobs and "if" not in jobs["authorize"], "missing mandatory authorization")
    for name, job in jobs.items():
        needs = job.get("needs", [])
        if isinstance(needs, str):
            needs = [needs]
        if name != "authorize":
            require("authorize" in needs and set(needs) <= jobs.keys(), "missing authorization dependency")
        if "uses" in job:
            require(name == "integration" and job["uses"] == "$/.github/workflows/integration.yml"
                    and (path.parent / "integration.yml").is_file(), "unexpected reusable workflow")
            continue
        if name != "authorize":
            require(job["environment"] in ("npm", "release"), "missing environment")
        verified = False
        for step in job["steps"]:
            action = step.get("uses", "")
            if action:
                require(re.fullmatch(r".+@[0-9a-f]{40}", action), f"unpinned action: {action}")
            command = step.get("run", "")
            if command:
                subprocess.run(["bash", "-n"], input=command, text=True, check=True)
            if step.get("id") == "qualification":
                require(not verified and "if" not in step and "continue-on-error" not in step,
                        "optional or duplicate control")
                require(f"git/blobs/{BLOB} " in command and DIGEST in command
                        and 'sha256sum --check --status' in command
                        and f'-- {channel} "$VERSION"' in command, "wrong verifier pin or channel")
                if name != "authorize":
                    require('--expected "$APPROVAL"' in command, "approval can change")
                verified = True
            if ("release-notes@" in action or "build-push-action@" in action or
                    re.search(r"imagetools create|npm publish|gh release create|gh api --method POST", command)):
                require(verified, f"unguarded write in {name}")
        require(verified, f"missing check in {name}")


def main():
    count = 0
    for channel, repos in REPOSITORIES.items():
        if channel == "go":  # released by its own workflow, without this verifier
            continue
        for repo in sorted(repos):
            filename = "release-postgres.yml" if channel == "postgres" else "release.yml"
            path = ROOT / repo / ".github/workflows" / filename
            audit(path, channel)
            print(f"Verified {repo}/{filename}")
            count += 1
    print(f"{count} workflows verified")


if __name__ == "__main__":
    main()
