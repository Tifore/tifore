"""Offline regression tests: a fake API records every attempted write."""

import copy
import unittest
from datetime import datetime, timezone

import retry_infrastructure as retry

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
SHA = "a" * 40
REPO = {"full_name": retry.REPOSITORY}


def fixture(workflow="ci.yml", event="pull_request", branch="ci/example"):
    run = {
        "id": 71, "path": f".github/workflows/{workflow}", "head_branch": branch,
        "head_repository": REPO, "head_sha": SHA, "event": event,
        "status": "completed", "conclusion": "cancelled", "run_attempt": 1,
        "created_at": "2026-12-22T10:00:00Z", "updated_at": "2026-12-22T11:00:00Z",
    }
    target, expected = retry.WORKFLOWS[workflow]
    jobs = [{"id": i, "name": name, "run_attempt": 1, "status": "completed",
             "conclusion": "success", "steps": [{"name": "Build"}]}
            for i, name in enumerate(sorted(expected), 90)]
    failed = next(j for j in jobs if j["name"] == target)
    failed.update(conclusion="cancelled", steps=[])
    return run, jobs, failed


class FakeApi:
    def __init__(self, workflow="ci.yml", event="pull_request", branch="ci/example"):
        self.workflow = workflow
        self.run, self.jobs, self.failed = fixture(workflow, event, branch)
        self.runs = [self.run]
        self.prs = [{"state": "open", "head": {"ref": branch, "sha": SHA, "repo": REPO},
                     "base": {"ref": "develop", "repo": REPO}}]
        self.branch_sha = SHA
        self.errors = [{"annotation_level": "failure", "message": retry.ACQUISITION_FAILURE}]
        self.notices = [{"annotation_level": "notice", "message": f"Tifore nightly source SHA: {SHA}"}]
        self.writes = []
        self.refreshed = self.run

    def __call__(self, path, *, method="GET", **params):
        if method == "POST":
            self.writes.append(path)
            return None
        if path == f"actions/workflows/{self.workflow}/runs":
            return {"workflow_runs": self.runs}
        if path == "actions/runs/71/jobs":
            return {"total_count": len(self.jobs), "jobs": self.jobs}
        if path == "actions/runs/71":
            return self.refreshed
        if path == f"check-runs/{self.failed['id']}/annotations":
            return self.errors
        if path.startswith("check-runs/"):
            return self.notices
        if path == "pulls":
            return self.prs
        if path.startswith("commits/"):
            return {"sha": self.branch_sha}
        raise AssertionError(f"Unexpected API read: {path}")

    def inspect(self, dry_run=False):
        return retry.inspect(self, self.workflow, NOW, dry_run)


class RetryTests(unittest.TestCase):
    def test_exact_hosted_runner_failure(self):
        api = FakeApi()
        self.assertEqual(api.inspect(), 1)
        self.assertEqual(api.writes, [f"actions/jobs/{api.failed['id']}/rerun"])

    def test_preview_never_writes(self):
        api = FakeApi()
        self.assertEqual(api.inspect(dry_run=True), 1)
        self.assertEqual(api.writes, [])

    def test_five_retries_maximum(self):
        for attempt in (5, 6, 7):
            with self.subTest(attempt=attempt):
                api = FakeApi()
                api.run["run_attempt"] = api.failed["run_attempt"] = attempt
                self.assertEqual(api.inspect(), int(attempt == 5))

    def test_real_build_or_test_failure(self):
        api = FakeApi()
        api.failed.update(conclusion="failure", steps=[{"name": "CTest", "conclusion": "failure"}])
        self.assertEqual(api.inspect(), 0)

    def test_user_cancel_without_acquisition_annotation(self):
        api = FakeApi()
        api.errors = []
        self.assertEqual(api.inspect(), 0)

    def test_unrelated_failure_annotation(self):
        api = FakeApi()
        api.errors.append({"annotation_level": "failure", "message": "Different error"})
        self.assertEqual(api.inspect(), 0)

    def test_a_second_job_failed(self):
        api = FakeApi()
        next(j for j in api.jobs if j is not api.failed)["conclusion"] = "failure"
        self.assertEqual(api.inspect(), 0)

    def test_unknown_job_names(self):
        api = FakeApi()
        api.failed["name"] = "Unexpected job"
        self.assertEqual(api.inspect(), 0)

    def test_fork_run(self):
        api = FakeApi()
        api.run["head_repository"] = {"full_name": "Someone/tifore"}
        self.assertEqual(api.inspect(), 0)

    def test_stale_or_closed_pr(self):
        for pulls in ([], [{"state": "open", "head": {"ref": "ci/example", "sha": "b" * 40, "repo": REPO},
                            "base": {"ref": "develop", "repo": REPO}}]):
            with self.subTest(pulls=pulls):
                api = FakeApi()
                api.prs = pulls
                self.assertEqual(api.inspect(), 0)

    def test_newer_run_blocks_older_run(self):
        api = FakeApi()
        api.runs.append(dict(api.run, id=72, created_at="2026-12-22T11:30:00Z", status="in_progress"))
        self.assertEqual(api.inspect(), 0)

    def test_backoff_or_old_run(self):
        for field, value in (("updated_at", "2026-12-22T11:55:00Z"),
                             ("created_at", "2026-12-20T10:00:00Z")):
            with self.subTest(field=field):
                api = FakeApi()
                api.run[field] = value
                self.assertEqual(api.inspect(), 0)

    def test_rerun_race(self):
        api = FakeApi()
        api.refreshed = dict(api.run, run_attempt=2, status="queued")
        self.assertEqual(api.inspect(), 0)

    def test_preserve_previous_successful_jobs(self):
        api = FakeApi()
        previous = copy.deepcopy(api.failed)
        api.run["run_attempt"] = 2
        api.failed.update(id=999, run_attempt=2)
        api.jobs.append(previous)
        self.assertEqual(api.inspect(), 1)
        self.assertEqual(api.writes, ["actions/jobs/999/rerun"])

    def test_push_is_current(self):
        api = FakeApi(event="push", branch="develop")
        self.assertEqual(api.inspect(), 1)
        api.branch_sha = "b" * 40
        self.assertEqual(api.inspect(), 0)

    def test_retry_rejects_identity_change_on_refresh(self):
        for changed in (dict(head_sha="b" * 40), dict(head_branch="other"), dict(id=19), dict(event="push")):
            api = FakeApi()
            api.refreshed = dict(api.run, **changed)
            self.assertEqual(retry.inspect(api, api.workflow, NOW, False), 0)
            self.assertFalse(api.writes)

    def test_no_retry_after_head_moves_during_refresh(self):
        api = FakeApi(event="push", branch="develop")

        def mutate(path, **kwargs):
            if path == "actions/runs/71":
                api.branch_sha = "c" * 40
            return api(path, **kwargs)

        self.assertEqual(retry.inspect(mutate, api.workflow, NOW, False), 0)
        self.assertFalse(api.writes)

    def test_non_base_schedule_never_retries(self):
        api = FakeApi(workflow="nightly-arm64.yml", event="schedule", branch="ci/untrusted")
        self.assertEqual(retry.inspect(api, api.workflow, NOW, False), 0)
        self.assertFalse(api.writes)

    def test_scheduled_main_still_uses_pinned_develop(self):
        api = FakeApi(workflow="nightly-arm64.yml", event="schedule", branch="main")
        api.run["head_sha"] = "b" * 40
        self.assertEqual(api.inspect(), 1)
        api.branch_sha = "c" * 40
        self.assertEqual(api.inspect(), 0)

    def test_nightly_missing_source_sha(self):
        api = FakeApi(workflow="nightly-arm64.yml", event="schedule", branch="main")
        api.notices = []
        self.assertEqual(api.inspect(), 0)

    def test_scheduled_develop_uses_original_sha(self):
        api = FakeApi(workflow="nightly-arm64.yml", event="schedule", branch="develop")
        api.notices = []
        self.assertEqual(api.inspect(), 1)


if __name__ == "__main__":
    unittest.main()
