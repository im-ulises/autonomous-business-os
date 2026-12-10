"""Fail closed unless the exact candidate has checks and independent review.

This is an extra deployment guard, not a substitute for protected environments.
No credentials or review body are printed.
"""
import json
import os
import re
from urllib.request import Request, urlopen


def api(path):
    req = Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path,
                  headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                           "Accept": "application/vnd.github+json",
                           "X-GitHub-Api-Version": "2022-11-28"})
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def verify(sha, pull, checks, reviews):
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or pull["head"]["sha"] != sha:
        raise SystemExit("Candidate is not the reviewed PR head")
    required = {"build", "test", "typecheck", "pyodide-dry-run"}
    for name in required:
        matching = [c for c in checks if c["name"] == name and c["head_sha"] == sha]
        if not matching or any(c["status"] != "completed" or c["conclusion"] != "success" for c in matching):
            raise SystemExit("Required check not green: " + name)
    latest = {}
    for review in sorted(reviews, key=lambda r: r["id"]):
        if review["state"] in {"APPROVED", "CHANGES_REQUESTED", "DISMISSED"}:
            latest[review["user"]["login"]] = review
    if any(r["state"] == "CHANGES_REQUESTED" for r in latest.values()):
        raise SystemExit("Outstanding request for changes")
    eligible = {"OWNER", "MEMBER", "COLLABORATOR"}
    if not any(user != pull["user"]["login"] and r["state"] == "APPROVED"
               and r.get("author_association") in eligible and r["commit_id"] == sha
               and r["user"].get("type") == "User"
               for user, r in latest.items()):
        raise SystemExit("Independent human collaborator approval on exact SHA required")


def main():
    sha = os.environ["GITHUB_SHA"]
    if sha != os.environ["REVIEWED_SHA"]:
        raise SystemExit("Requested SHA does not match checkout")
    # Release PR must be explicitly set in the protected staging environment
    # when a consolidated successor replaces the stacked MVP PR.
    number = os.environ.get("RELEASE_PR", "31")
    if not number.isdecimal():
        raise SystemExit("Invalid release PR")
    pull = api("/pulls/" + number)
    checks = api("/commits/" + sha + "/check-runs?per_page=100")
    if checks["total_count"] > len(checks["check_runs"]):
        raise SystemExit("Paginated checks need manual reconciliation")
    reviews = api("/pulls/" + number + "/reviews?per_page=100")
    if len(reviews) >= 100:
        raise SystemExit("Paginated reviews need manual reconciliation")
    verify(sha, pull, checks["check_runs"], reviews)
    print("Candidate review and required checks verified")


if __name__ == "__main__":
    main()
