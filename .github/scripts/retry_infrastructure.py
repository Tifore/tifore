"""Retry only confirmed GitHub-hosted macOS runner acquisition failures."""

import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

REPOSITORY = "Tifore/tifore"
ACQUISITION_FAILURE = (
    "The job was not acquired by Runner of type hosted even after multiple attempts"
)
MAX_ATTEMPTS = 6  # One original attempt plus at most five re-runs.
MAX_AGE = timedelta(hours=24)
BACKOFF = timedelta(minutes=10)
BASE_BRANCHES = {"main", "develop"}
MAC_INTEL = "macOS x64 (Apple Clang) / Debug + Release"
MAC_ARM = "macOS ARM64 (Apple Clang) / Debug + Release"
SOURCE_JOB = "Select source revision"
CI_JOBS = {
    f"{platform} / {configuration}"
    for platform in ("Windows x64 (MSVC)", "Linux x64 (GCC)")
    for configuration in ("Debug", "Release")
} | {MAC_INTEL}
WORKFLOWS = {
    "ci.yml": (MAC_INTEL, CI_JOBS),
    "nightly-arm64.yml": (MAC_ARM, {SOURCE_JOB, MAC_ARM}),
}


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value) is not None


class GitHub:
    """Fixed-repository REST client; never request URLs returned by PR data."""

    def __init__(self, token):
        self.token = token

    def __call__(self, path, *, method="GET", **params):
        url = f"https://api.github.com/repos/{REPOSITORY}/{path}"
        if params:
            url += "?" + urlencode(params)
        request = Request(url, method=method, headers={
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
            "User-Agent": "Tifore-infrastructure-retry",
        })
        with urlopen(request, timeout=15) as response:
            body = response.read()
        return json.loads(body) if body else None


def latest_runs(runs):
    """Do not resurrect an older run when a newer run exists for its branch/event."""
    seen = set()
    for run in sorted(runs, key=lambda item: (item["created_at"], item["id"]), reverse=True):
        key = (run["event"], run["head_branch"], (run.get("head_repository") or {}).get("full_name"))
        if key not in seen:
            seen.add(key)
            yield run


def eligible_run(run, workflow, now):
    return (
        run.get("path") == f".github/workflows/{workflow}"
        and (run.get("head_repository") or {}).get("full_name") == REPOSITORY
        and run.get("status") == "completed"
        and run.get("conclusion") in {"failure", "cancelled"}
        and 1 <= run.get("run_attempt", 0) < MAX_ATTEMPTS
        and valid_sha(run.get("head_sha"))
        and timedelta(0) <= now - timestamp(run["created_at"]) <= MAX_AGE
        and now - timestamp(run["updated_at"]) >= BACKOFF
    )


def latest_jobs(api, run):
    # Include previous successful jobs preserved by a targeted re-run.
    result = api(f"actions/runs/{run['id']}/jobs", filter="all", per_page=100)
    if result["total_count"] > len(result["jobs"]):
        return {}  # Fail closed if the complete history is not available.
    jobs = {}
    for job in result["jobs"]:
        if job["name"] not in jobs or job["run_attempt"] > jobs[job["name"]]["run_attempt"]:
            jobs[job["name"]] = job
    return jobs


def annotations(api, job):
    # The Actions job ID is the check-run ID in the observed GitHub responses.
    return api(f"check-runs/{job['id']}/annotations", per_page=100)


def retryable_job(api, run, workflow, jobs):
    target, expected_jobs = WORKFLOWS[workflow]
    if set(jobs) != expected_jobs:
        return None
    job = jobs[target]
    if (
        job.get("status") != "completed"
        or job.get("conclusion") not in {"failure", "cancelled"}
        or job.get("steps") != []
        or job.get("run_attempt") != run["run_attempt"]
        or any(other.get("conclusion") != "success" for name, other in jobs.items() if name != target)
    ):
        return None
    failures = [a["message"] for a in annotations(api, job) if a.get("annotation_level") == "failure"]
    return job if failures == [ACQUISITION_FAILURE] else None


def current_branch_sha(api, branch):
    if branch not in BASE_BRANCHES:
        return None
    return api(f"commits/{quote(branch, safe='')}").get("sha")


def source_is_current(api, run, workflow, jobs):
    event, branch, sha = run["event"], run["head_branch"], run["head_sha"]
    if workflow == "ci.yml" and event == "pull_request":
        # GitHub sometimes returns an empty pull_requests array, even for PR runs.
        # Resolve the current open PR by its same-repository head branch instead.
        pulls = api("pulls", state="open", head=f"Tifore:{branch}", per_page=100)
        matches = [p for p in pulls if (
            p["state"] == "open"
            and p["head"]["ref"] == branch
            and p["head"]["sha"] == sha
            and (p["head"].get("repo") or {}).get("full_name") == REPOSITORY
            and p["base"]["ref"] in BASE_BRANCHES
            and (p["base"].get("repo") or {}).get("full_name") == REPOSITORY
        )]
        return len(pulls) == 1 and len(matches) == 1
    if workflow == "ci.yml" and event in {"push", "workflow_dispatch"}:
        return current_branch_sha(api, branch) == sha
    if workflow == "nightly-arm64.yml" and event in {"schedule", "workflow_dispatch"} and branch in BASE_BRANCHES:
        source_branch = "develop" if event == "schedule" else branch
        if event == "workflow_dispatch" or branch == "develop":
            return current_branch_sha(api, source_branch) == sha
        # When main becomes default, the scheduled run still pins develop.
        # Recover only a SHA recorded by the trusted, successful source job.
        prefix = "Tifore nightly source SHA: "
        notices = [a["message"][len(prefix):] for a in annotations(api, jobs[SOURCE_JOB])
                   if a.get("annotation_level") == "notice" and a["message"].startswith(prefix)]
        return (len(notices) == 1 and valid_sha(notices[0])
                and current_branch_sha(api, source_branch) == notices[0])
    return False


def inspect(api, workflow, now, dry_run):
    runs = api(f"actions/workflows/{workflow}/runs", per_page=100)["workflow_runs"]
    requested = 0
    for run in latest_runs(runs):
        if not eligible_run(run, workflow, now):
            continue
        jobs = latest_jobs(api, run)
        target = retryable_job(api, run, workflow, jobs)
        if target is None or not source_is_current(api, run, workflow, jobs):
            continue
        # Refresh immediately before requesting a retry; avoid overlapping attempts.
        current = api(f"actions/runs/{run['id']}")
        identity = ("id", "event", "head_sha", "head_branch", "run_attempt")
        if any(current.get(key) != run[key] for key in identity) or not eligible_run(current, workflow, now):
            continue
        if not source_is_current(api, current, workflow, jobs):
            continue
        print(f"{'Would retry' if dry_run else 'Requesting retry for'} run {run['id']}, "
              f"job {target['id']}, next attempt {run['run_attempt'] + 1}/{MAX_ATTEMPTS}")
        if not dry_run:
            api(f"actions/jobs/{target['id']}/rerun", method="POST")
        requested += 1
    return requested


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Retry automation is restricted to Tifore/tifore")
    dry_run = os.environ.get("TIFORE_RETRY_DRY_RUN", "true").lower() != "false"
    api = GitHub(os.environ["GH_TOKEN"])
    now = datetime.now(timezone.utc)
    count = sum(inspect(api, workflow, now, dry_run) for workflow in WORKFLOWS)
    print(f"Eligible runner acquisition retries: {count}; dry run: {dry_run}")


if __name__ == "__main__":
    main()
