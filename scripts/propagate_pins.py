"""Reconcile immutable Baseveo workflow pins without executing consumer code."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

DIRECTORY = ".github/workflows"
CALL = re.compile(
    r"^( +uses: +['\"]?baseveo/\.github/\.github/workflows/"
    r"(reusable-[a-z0-9-]+\.yml)@)([0-9a-f]{40})(?=['\"]?[ \t]*(?:#.*)?\r?$)",
    re.I | re.M,
)


def targets():
    # A later edit to another workflow must not churn every consumer.
    return {
        p.name: subprocess.check_output(
            ["git", "log", "-1", "--first-parent", "--format=%H", "--", str(p)],
            text=True,
        ).strip()
        for p in Path(DIRECTORY).glob("reusable-*.yml")
    }


def replace_pins(content, pins):
    def replace(match):
        sha = pins.get(match[2])
        if not sha:
            return match[0]
        if not re.fullmatch("[0-9a-f]{40}", sha):
            raise ValueError("Invalid target SHA")
        return match[1] + sha

    return CALL.sub(replace, content)


def api(endpoint, payload=None):
    command = ["gh", "api", endpoint]
    if payload is not None:
        command += ["--input", "-"]
    result = subprocess.run(command, input=json.dumps(payload) if payload else None,
                            text=True, capture_output=True)
    if result.returncode:
        # Never log remote content, credentials, or GraphQL request bodies.
        raise RuntimeError(f"GitHub API request failed: {endpoint.split('?')[0]}")
    return json.loads(result.stdout)


def graphql(query, **variables):
    return api("graphql", {"query": query, "variables": variables})["data"]


def changes(repo, base, pins):
    root = f"repos/{repo}/contents"
    result = {}
    for entry in api(f"{root}/{DIRECTORY}?ref={base}"):
        if entry["type"] != "file" or not re.fullmatch(r"[\w.-]+\.ya?ml", entry["name"]):
            continue
        path = f"{DIRECTORY}/{entry['name']}"
        blob = api(f"{root}/{path}?ref={base}")
        if blob.get("encoding") != "base64":
            raise ValueError(f"Unsupported workflow: {path}")
        original = base64.b64decode(blob["content"]).decode()
        updated = replace_pins(original, pins)
        if updated != original:
            result[path] = updated
    return result


def commit(repo, branch, base, files):
    graphql("""
        mutation($input: CreateCommitOnBranchInput!) {
          createCommitOnBranch(input: $input) { commit { oid } }
        }""", input={
        "branch": {"repositoryNameWithOwner": repo, "branchName": branch},
        "expectedHeadOid": base,
        "message": {
            "headline": "ci: refresh shared workflow pins",
            "body": "Track the merged Baseveo workflows by full SHA. Only caller pins "
                    "changed. The DCO check verifies the diff and the pinned revisions.",
        },
        "fileChanges": {"additions": [
            {"path": path, "contents": base64.b64encode(text.encode()).decode()}
            for path, text in files.items()
        ]},
    })


def request_merge(repo, pr):
    # Request deferred native auto-merge only. Never approve or merge directly.
    if not api(f"repos/{repo}")["allow_auto_merge"]:
        raise RuntimeError(f"Auto-merge disabled for {repo}")
    if not pr.get("auto_merge"):
        graphql("""
            mutation($id: ID!) {
              enablePullRequestAutoMerge(input:{pullRequestId:$id, mergeMethod:REBASE}) {
                pullRequest { number }
              }
            }""", id=pr["node_id"])
    return pr["html_url"]


def reconcile(repo, pins, apply):
    root = f"repos/{repo}"
    base = api(f"{root}/git/ref/heads/main")["object"]["sha"]
    files = changes(repo, base, pins)
    if not files:
        return "up to date"
    if not apply:
        return "would update " + ", ".join(sorted(files))
    digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    branch = f"ci/shared-pins-{digest}"
    prs = api(f"{root}/pulls?state=open&head=baseveo:{branch}&base=main")
    if prs:
        pr = prs[0]
        if pr["user"]["login"] != "baseveo-workflow-pins[bot]" or pr["head"]["repo"]["full_name"] != repo:
            raise RuntimeError("Branch already in use")
        return request_merge(repo, pr)

    refs = api(f"{root}/git/matching-refs/heads/{branch}")
    ref = next((r for r in refs if r["ref"] == f"refs/heads/{branch}"), None)
    if not ref:
        api(f"{root}/git/refs", {"ref": f"refs/heads/{branch}", "sha": base})
    if not ref or ref["object"]["sha"] == base:
        commit(repo, branch, base, files)
    else:
        # A previous attempt can stop between creating a commit and opening its PR.
        previous = api(f"{root}/commits/{ref['object']['sha']}")
        if ((previous.get("author") or {}).get("login") != "baseveo-workflow-pins[bot]"
                or [p["sha"] for p in previous["parents"]] != [base]
                or {f["filename"] for f in previous["files"]} != set(files)
                or changes(repo, ref["object"]["sha"], pins)):
            raise RuntimeError("Unexpected branch contents, review before retrying")

    links = sorted({f"[{m[2]}](https://github.com/baseveo/.github/commit/{m[3]})"
                    for text in files.values() for m in CALL.finditer(text)})
    pr = api(f"{root}/pulls", {
        "head": branch, "base": "main", "title": "ci: refresh shared workflow pins",
        "body": "Update the immutable workflow references to the merged revisions.\n\n"
                + "\n".join("- " + link for link in links)
                + "\n\nReview the changes and required checks before approving.",
    })
    return request_merge(repo, pr)


def main():
    name = os.environ["CONSUMER"]
    if not re.fullmatch("baseveo-[a-z0-9-]+", name):
        raise ValueError("Invalid consumer")
    pins = targets()
    if not pins:
        raise RuntimeError("No reusable workflows found")
    repo = "baseveo/" + name
    print(repo, reconcile(repo, pins, os.getenv("APPLY") == "true"))


if __name__ == "__main__":
    main()
