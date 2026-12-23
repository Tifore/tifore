"""No shell, network or real Project in this suite."""

import os
import unittest
from unittest.mock import patch, Mock

import pr_lifecycle as life
from ci_evidence import CI_JOBS, green_push

SHA = "a" * 40
PR = life.REPO_URL + "/pull/20"
ISSUE = life.REPO_URL + "/issues/12"


def api_fixture():
    run = dict(id=14, path=".github/workflows/ci.yml", head_sha=SHA, head_branch="develop",
               event="push", head_repository={"full_name": life.REPOSITORY},
               status="completed", conclusion="success")
    jobs = [dict(name=name, run_attempt=1, conclusion="success") for name in sorted(CI_JOBS)]
    return [dict(total_count=1, workflow_runs=[run]), dict(total_count=len(jobs), jobs=jobs)]


class Evidence(unittest.TestCase):
    def test_exact_sha_and_jobs(self):
        self.assertTrue(green_push(Mock(side_effect=api_fixture()), "develop", SHA))

    def test_wrong_sha(self):
        self.assertFalse(green_push(Mock(side_effect=api_fixture()), "develop", "b" * 40))

    def test_absent_or_failed_check(self):
        for conclusion in ("skipped", "failure", None):
            data = api_fixture()
            data[1]["jobs"][0]["conclusion"] = conclusion
            self.assertFalse(green_push(Mock(side_effect=data), "develop", SHA))
        data = api_fixture()
        data[1]["jobs"].pop()
        self.assertFalse(green_push(Mock(side_effect=data), "develop", SHA))

    def test_newer_pending_run(self):
        data = api_fixture()
        runs = data[0]["workflow_runs"]
        runs.append(dict(runs[0], id=15, status="queued"))
        data[0]["total_count"] = 2
        self.assertFalse(green_push(Mock(side_effect=data), "develop", SHA))


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.pr = dict(url=PR, state="OPEN", isDraft=False, baseRefName="develop", headRefOid=SHA,
                       body="## Summary\n\nRefs #12\n", headRepository={"nameWithOwner": life.REPOSITORY},
                       milestone=None, reviewDecision=None, mergeCommit={"oid": SHA},
                       latestReviews={"nodes": [], "pageInfo": {"hasNextPage": False}})
        self.issue = dict(url=ISSUE, state="OPEN", milestone={"number": 2, "state": "OPEN"})
        self.cards = {PR: ("a", "Backlog", "OPEN"), ISSUE: ("b", "Todo", "OPEN")}
        self.snapshot = (("p", "s", {"In Review": "r", "In Progress": "w", "Done": "d"}), self.cards)
        self.api = Mock(side_effect=api_fixture())
        graphql = patch.object(life, "graphql", return_value={"repository": {"pullRequest": self.pr, "issue": self.issue}})
        self.graph = graphql.start()
        self.addCleanup(graphql.stop)

    def plan(self, **kw):
        return life.plan(self.snapshot, 20, self.api, **kw)

    def merge(self):
        self.cards[PR] = ("a", "Backlog", "MERGED")
        self.pr["state"] = "MERGED"

    def test_regular_and_reopened(self):
        for old in ("Backlog", "Done", "Todo"):
            self.cards[PR] = ("a", old, "OPEN")
            self.assertEqual(self.plan()[0][3], "In Review")

    def test_draft_and_requested_changes(self):
        self.pr["isDraft"] = True
        self.assertEqual(self.plan()[0][3], "In Progress")
        self.pr["isDraft"] = False
        self.pr["latestReviews"]["nodes"] = [{"state": "CHANGES_REQUESTED"}]
        self.assertEqual(self.plan()[0][3], "In Progress")

    def test_no_implicit_issue_intent(self):
        self.pr["body"] = "Closes #12"
        self.assertEqual([x[1] for x in self.plan()], [PR])

    def test_closed_not_merged(self):
        self.pr["state"] = "CLOSED"
        self.cards[PR] = ("a", "In Review", "CLOSED")
        self.assertEqual(self.plan(), [])

    def test_merge_preserves_issue(self):
        self.merge()
        self.assertEqual([x[1:4] for x in self.plan(issue=12)], [(PR, "Backlog", "Done")])

    def test_approved_completion(self):
        self.merge()
        self.assertEqual([x[1] for x in self.plan(issue=12, complete=True)], [ISSUE, PR])

    def test_completion_without_success(self):
        self.merge()
        self.api = Mock(return_value={"workflow_runs": []})
        with self.assertRaises(ValueError):
            self.plan(issue=12, complete=True)

    def test_forks_and_wrong_references(self):
        self.pr["body"] = "Refs #123"
        with self.assertRaises(ValueError):
            self.plan(issue=12)
        self.pr.update(body="Refs #12", headRepository={"nameWithOwner": "someone/tifore"})
        with self.assertRaises(ValueError):
            self.plan(issue=12)
        self.assertEqual(len(self.plan()), 1)

    def test_numbered_branch_mismatch(self):
        self.pr["headRefName"] = "ci/34-unrelated"
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.plan(issue=12)

    def test_manual_done_issue_kept(self):
        self.cards[ISSUE] = ("b", "Done", "OPEN")
        with self.assertRaisesRegex(ValueError, "Preserve"):
            self.plan(issue=12)

    def test_closed_project_cannot_be_edited(self):
        self.graph.return_value = {"organization": {"projectV2": {"closed": True}}}
        with self.assertRaisesRegex(ValueError, "project"):
            life.board()

    @patch.dict(os.environ, {"MILESTONE_TOKEN": ""})
    @patch.object(life, "execute")
    def test_missing_milestone_token_stops_entire_plan(self, write):
        with self.assertRaisesRegex(ValueError, "No milestone token"):
            life.reconcile(20, self.snapshot, self.api, apply=True, issue=12, inherit=True)
        write.assert_not_called()

    def test_missing_and_stale(self):
        del self.cards[PR]
        with self.assertRaises(ValueError):
            self.plan()
        self.cards[PR] = ("a", "Todo", "MERGED")
        with self.assertRaises(ValueError):
            self.plan()

    def test_milestone_only_when_requested_and_empty(self):
        self.assertEqual(len(self.plan(issue=12)), 2)
        self.assertEqual(self.plan(issue=12, inherit=True)[1][0], "milestone")
        self.pr["milestone"] = {"number": 3}
        self.assertEqual(len(self.plan(issue=12, inherit=True)), 2)

    def test_idempotent(self):
        self.cards[PR] = ("a", "In Review", "OPEN")
        self.assertEqual(self.plan(), [])

    @patch.object(life, "execute")
    def test_preview_and_changed_state(self, write):
        life.reconcile(20, self.snapshot, self.api)
        write.assert_not_called()
        changed = (self.snapshot[0], {PR: ("a", "In Review", "OPEN")})
        with patch.object(life, "board", return_value=changed), self.assertRaises(ValueError):
            life.reconcile(20, self.snapshot, self.api, True)
        write.assert_not_called()

    @patch.object(life, "execute")
    def test_successful_write_and_api_error(self, write):
        with patch.object(life, "board", return_value=self.snapshot):
            life.reconcile(20, self.snapshot, self.api, True)
        write.assert_called_once()
        self.graph.side_effect = RuntimeError("API unavailable")
        with self.assertRaises(RuntimeError):
            self.plan()

    @patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule", "GITHUB_REPOSITORY": life.REPOSITORY,
                            "GITHUB_REF": "refs/heads/develop", "GITHUB_REF_PROTECTED": "true",
                            "DEFAULT_BRANCH": "develop", "PROJECT_MODE": "apply", "CI_TOKEN": "fixture",
                            "COMPLETE": "true", "ISSUE_NUMBER": "12", "INHERIT": "true"})
    def test_schedule_never_passes_issue_intent(self):
        with patch.object(life, "board", return_value=self.snapshot), patch.object(life, "reconcile") as run:
            life.main()
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], 20)
            self.assertEqual(run.call_args.kwargs, {})

    @patch.dict(os.environ, {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": life.REPOSITORY,
                            "GITHUB_REF": "refs/heads/develop", "GITHUB_REF_PROTECTED": "true",
                            "DEFAULT_BRANCH": "develop", "PROJECT_MODE": "preview", "CI_TOKEN": "fixture",
                            "DO_APPLY": "true", "PR_NUMBER": "20", "ISSUE_NUMBER": "12"})
    def test_preview_mode_overrides_dispatch_apply(self):
        with patch.object(life, "board", return_value=self.snapshot), patch.object(life, "reconcile") as run:
            life.main()
            self.assertFalse(run.call_args.args[3])

    def test_scheduled_main_honors_manual_holds_and_ignores_issues(self):
        self.cards[life.REPO_URL + "/pull/31"] = ("c", "Blocked", "OPEN")
        self.cards[life.REPO_URL + "/pull/32"] = ("d", "Done", "MERGED")
        self.cards[life.REPO_URL + "/pull/33"] = ("e", "Backlog", "CLOSED")
        env = dict(GITHUB_REPOSITORY=life.REPOSITORY, GITHUB_EVENT_NAME="schedule",
                   GITHUB_REF="refs/heads/main", GITHUB_REF_PROTECTED="true",
                   DEFAULT_BRANCH="main", PROJECT_MODE="preview", CI_TOKEN="fixture")
        with patch.dict(os.environ, env), patch.object(life, "board", return_value=self.snapshot), \
                patch.object(life, "reconcile") as run:
            life.main()
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], 20)
            self.assertFalse(run.call_args.args[3])
            self.assertEqual(run.call_args.kwargs, {})

    def test_merged_reference_in_preview_does_not_close_issue(self):
        self.merge()
        self.cards[PR] = ("a", "Done", "MERGED")
        with patch.object(life, "execute") as write, patch("builtins.print") as report:
            life.reconcile(20, self.snapshot, self.api, issue=12)
            write.assert_not_called()
            report.assert_any_call("Issue #12: reference verified, no issue change requested (complete=false)")
            report.assert_any_call("PR #20: no updates")

    def test_closed_unmerged_never_completes_an_issue(self):
        self.pr["state"] = "CLOSED"
        self.cards[PR] = ("a", "In Review", "CLOSED")
        with self.assertRaisesRegex(ValueError, "Completion"):
            self.plan(issue=12, complete=True)

    def test_manual_protected_main_rejects_old_default_branch(self):
        env = dict(GITHUB_REPOSITORY=life.REPOSITORY, GITHUB_EVENT_NAME="workflow_dispatch",
                   GITHUB_REF="refs/heads/develop", GITHUB_REF_PROTECTED="true",
                   DEFAULT_BRANCH="main", PROJECT_MODE="preview", CI_TOKEN="fixture")
        with patch.dict(os.environ, env), self.assertRaisesRegex(ValueError, "protected default"):
            life.main()
        self.graph.assert_not_called()

    def test_pagination_archive_and_duplicate(self):
        def page(more, archived):
            items = {"pageInfo": {"hasNextPage": more, "endCursor": "next"},
                     "nodes": [dict(id="a", isArchived=archived, fieldValueByName=None,
                                    content={"__typename": "PullRequest", "url": PR, "state": "OPEN"})]}
            return {"organization": {"projectV2": dict(id="p", url=life.PROJECT, title="Tifore Development", closed=False,
                                                       field={"id": "s", "options": [
                                                           {"id": k, "name": k} for k in
                                                           ("Backlog", "Todo", "In Progress", "In Review", "Done")]}, items=items)}}
        self.graph.side_effect = [page(True, True), page(False, False)]
        self.assertEqual(len(life.board()[1]), 1)
        self.graph.side_effect = [page(True, False), page(False, False)]
        with self.assertRaises(ValueError):
            life.board()

    @patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request", "GITHUB_REPOSITORY": life.REPOSITORY})
    def test_untrusted_event(self):
        with self.assertRaises(ValueError):
            life.main()
        self.graph.assert_not_called()


if __name__ == "__main__":
    unittest.main()
