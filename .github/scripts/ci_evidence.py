"""Verify the post-merge push, including preserved jobs from prior CI attempts."""

from retry_infrastructure import BASE_BRANCHES, CI_JOBS, REPOSITORY, latest_jobs, valid_sha


def green_push(api, branch, sha):
    if branch not in BASE_BRANCHES or not valid_sha(sha):
        return False
    result = api("actions/workflows/ci.yml/runs", head_sha=sha, branch=branch, event="push", per_page=100)
    runs = result["workflow_runs"]
    if not runs or result["total_count"] != len(runs):
        return False
    run = max(runs, key=lambda value: value["id"])
    if (run["path"] != ".github/workflows/ci.yml" or run["head_sha"] != sha
            or run["head_branch"] != branch or run["event"] != "push"
            or (run.get("head_repository") or {}).get("full_name") != REPOSITORY
            or run["status"] != "completed" or run["conclusion"] != "success"):
        return False
    jobs = latest_jobs(api, run)
    return CI_JOBS <= jobs.keys() and all(jobs[name]["conclusion"] == "success" for name in CI_JOBS)
