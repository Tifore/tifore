"""Offline command tests. GitHub responses are fixtures and the only real Git is temporary."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tifore as t
import tifore_workflow as w
import github_admin


BRANCH = "ci/12-automate-pull-request-and-issue-lifecycle"
TOPIC = ("ci", BRANCH.split("/")[1], BRANCH, "develop")
SHA = "a" * 40
OLDER = "b" * 40
MERGE = "c" * 40


def pr(**changes):
    values = dict(number=27, body="Summary\n\nRefs #12\n", headRefOid=SHA,
                  isDraft=True, state="OPEN", headRefName=BRANCH, baseRefName="develop",
                  isCrossRepository=False, url=t.pr_url(27), reviewDecision="", mergeCommit=None)
    return dict(values, **changes)


def response(text=""):
    return subprocess.CompletedProcess([], 0, stdout=text, stderr="")


def card(url, status):
    return {"content": {"url": url}, "isArchived": False, "status": {"name": status}}


class Interface(unittest.TestCase):
    def test_existing_commands(self):
        for command in ("setup", "doctor", "verify --full --github", "audit", "issue 12",
                        "issues --limit 4", "start 12", "pr 12 --title Example --summary Change",
                        "track-pr 27 --issue 12", "cleanup 27", "release 0.1.0", "hotfix 0.0.2"):
            with self.subTest(command=command):
                self.assertTrue(callable(t.parser().parse_args(command.split()).handler))

    def test_short_help(self):
        output = t.parser().format_help()
        self.assertIn("Daily commands", output)
        self.assertIn("finish", output)
        self.assertNotIn("\\n", output)

    def test_no_argument_is_status(self):
        self.assertIs(t.parser().parse_args([]).handler, w.status)

    def test_issue_list_and_detail(self):
        with patch.object(t, "issues", return_value=0) as listing, patch.object(t, "issue", return_value=0) as show:
            self.assertEqual(t.main(["issue"]), 0)
            self.assertEqual(t.main(["issues"]), 0)
            self.assertEqual(t.main(["issue", "12"]), 0)
            self.assertEqual(listing.call_count, 2)
            self.assertEqual(show.call_args.args[0].number, 12)

    def test_choose_an_issue(self):
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="#12"), \
             patch.object(t, "issues"), patch.object(t, "start", return_value=0) as launch:
            self.assertEqual(t.main(["start", "--preview"]), 0)
            self.assertEqual(launch.call_args.args[0].number, 12)
            self.assertTrue(launch.call_args.args[0].preview)

    def test_empty_selection_cancels(self):
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value=""), \
             patch.object(t, "issues"), patch.object(t, "start") as launch:
            self.assertEqual(t.main(["start"]), 0)
            launch.assert_not_called()

    def test_check_default_and_offline(self):
        with patch.object(t, "doctor", return_value=0) as doctor, patch.object(t, "verify", return_value=0) as verify:
            self.assertEqual(t.main(["check"]), 0)
            self.assertTrue(verify.call_args.args[0].full and verify.call_args.args[0].github)
            self.assertEqual(t.main(["check", "--offline"]), 0)
            self.assertFalse(verify.call_args.args[0].github)
            doctor.assert_called_once()

    def test_refuse_ambiguous_flags(self):
        for command in ("pr --draft --closes", "sync --preview --yes", "finish --yes",
                        "pr --clo", "pr --track --no-track"):
            with self.subTest(command=command), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                t.parser().parse_args(command.split())


class Guided(unittest.TestCase):
    def stub(self, obj, name, value=None):
        return self.enterContext(patch.object(obj, name, return_value=value))

    def setUp(self):
        self.current = pr()
        self.api = self.stub(t, "gh")
        self.git = self.stub(t, "git", response())
        self.pr = self.stub(t, "get_pull_request", self.current)
        self.open = self.stub(t, "open_prs", [self.current])
        self.issue = self.stub(t, "get_issue", dict(number=12, title="Automation", state="OPEN", labels=[]))
        self.snapshot = self.stub(t, "project_snapshot", [card(t.pr_url(27), "Backlog"), card(t.issue_url(12), "Todo")])
        self.sha = self.stub(w, "head", SHA)
        self.links = self.stub(w, "closing_links", set())
        self.confirm = self.stub(t, "confirm", True)
        self.stub(t, "default_branch", "develop")
        self.stub(t, "topic_config", {"prefix": "ci/", "parent": "develop"})
        self.stub(t, "current_topic", TOPIC)
        for name in ("check_repository", "check_origin", "require_publish_origin", "flow_version",
                     "require_flow_sync", "require_clean", "require_no_other_topic_worktree"):
            self.stub(t, name)
        self.stub(t, "remote_head", SHA)
        self.stub(t, "is_ancestor", True)
        self.stub(t, "run", response())
        self.verify = self.stub(t, "verify", 0)

    def test_no_command_explains_current_draft(self):
        self.git.side_effect = [response(BRANCH), response()]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(t.main([]), 0)
        self.assertIn("Refs #12", out.getvalue())
        self.assertIn("Next: git tifore ready", out.getvalue())
        self.api.assert_not_called()
        self.confirm.assert_not_called()

    def test_develop_suggests_start_without_github(self):
        self.git.side_effect = [response("develop"), response()]
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(t.main([]), 0)
        self.assertIn("Next: git tifore start", out.getvalue())
        self.open.assert_not_called()
        self.api.assert_not_called()

    def test_default_preview_infers_and_tracks_issue(self):
        self.assertEqual(t.main(["sync", "--preview"]), 0)
        self.issue.assert_called_once_with(12)
        self.api.assert_not_called()
        self.confirm.assert_not_called()

    def test_draft_moves_both_cards(self):
        self.assertEqual(t.main(["sync"]), 0)
        self.assertEqual(self.api.call_count, 2)
        for edit, url in zip(self.api.call_args_list, (t.pr_url(27), t.issue_url(12))):
            self.assertEqual(edit.args[:2], ("project", "item-edit"))
            self.assertEqual(edit.args[-1], "In Progress")
            self.assertIn(url, edit.args)

    def test_cards_already_synced(self):
        self.snapshot.return_value = [card(t.pr_url(27), "In Progress"), card(t.issue_url(12), "In Progress")]
        self.assertEqual(t.main(["sync"]), 0)
        self.api.assert_not_called()

    def test_no_issue_from_body_alone(self):
        self.current.update(headRefName="ci/example")
        with self.assertRaises(t.ToolError):
            w.relation(self.current)
        self.assertEqual(w.relation(self.current, 12), 12)

    def test_ambiguous_or_mismatched_issue(self):
        for text in ("", "Refs #13", "Refs #12\nRefs #13", "Closes #12", "Refs #12\nCloses #12"):
            self.current.update(body=text)
            self.assertEqual(t.main(["sync", "--yes"]), 1)
        self.api.assert_not_called()

    def test_closes_verified_against_github(self):
        self.current.update(body="Closes #12\r\n", isDraft=False)
        self.assertEqual(t.main(["sync", "--preview"]), 1)
        self.links.return_value = {t.issue_url(12).lower()}
        self.assertEqual(t.main(["sync", "--preview"]), 0)
        self.links.return_value.add("https://github.com/other/other/issues/12")
        self.assertEqual(t.main(["sync", "--preview"]), 1)

    def test_reference_conflicts_with_real_link(self):
        self.links.return_value = {t.issue_url(12).lower()}
        self.assertEqual(t.main(["sync", "--yes"]), 1)
        self.api.assert_not_called()

    def test_wrong_pr_and_duplicate_candidates(self):
        self.pr.return_value = pr(headRefName="ci/12-another")
        self.assertEqual(t.main(["sync", "27"]), 1)
        self.open.return_value *= 2
        self.assertEqual(t.main(["sync"]), 1)
        self.api.assert_not_called()

    def test_change_during_confirmation(self):
        self.pr.side_effect = [pr(), pr(), pr(headRefOid=OLDER)]
        self.assertEqual(t.main(["sync"]), 1)
        self.api.assert_not_called()

    def test_single_ready_command(self):
        self.pr.side_effect = [pr(), pr(), pr(isDraft=False), pr(isDraft=False), pr(isDraft=False)]
        self.assertEqual(t.main(["ready"]), 0)
        self.api.assert_any_call("pr", "ready", "27", "--repo", t.REPOSITORY)
        self.assertEqual([x.args[-1] for x in self.api.call_args_list[1:]], ["In Review"] * 2)

    def test_ready_preview_and_cancel(self):
        self.confirm.return_value = False
        for options in (["--preview"], []):
            self.assertEqual(t.main(["ready", *options]), 0)
        self.api.assert_not_called()

    def test_explicit_close_preserves_the_description(self):
        before = pr(body="Summary\r\nRefs #12\r\nMore text")
        ready = dict(before, isDraft=False)
        after = dict(ready, body=ready["body"].replace("Refs", "Closes"))
        self.pr.side_effect = [before, before, ready, after]
        self.links.side_effect = [set(), set(), set(), {t.issue_url(12).lower()}]
        self.assertEqual(t.main(["ready", "--no-track", "--closes"]), 0)
        self.api.assert_any_call("pr", "edit", "27", "--repo", t.REPOSITORY, "--body=" + after["body"])

    def test_close_rechecks_body_after_ready(self):
        self.pr.side_effect = [pr(), pr(), pr(isDraft=False, body="Updated\nRefs #12")]
        self.assertEqual(t.main(["ready", "--closes"]), 1)
        self.assertEqual([x.args[1] for x in self.api.call_args_list], ["ready"])

    def test_closure_blocked_on_other_base(self):
        t.default_branch.return_value = "main"
        self.assertEqual(t.main(["ready", "--closes"]), 1)
        self.api.assert_not_called()

    def test_close_preview_does_not_edit(self):
        self.assertEqual(t.main(["ready", "--closes", "--preview"]), 0)
        self.api.assert_not_called()

    def test_push_catches_up_after_api_lag(self):
        self.pr.side_effect = [pr(headRefOid=OLDER), pr()]
        with patch.object(w.time, "sleep") as pause:
            self.assertEqual(w.follow_up(27, BRANCH, 12, SHA, tracking=False,
                                        expected_draft=True, expected_closes=False), 0)
            pause.assert_called_once()

    def test_actual_new_pr_creation_and_link_check(self):
        self.open.return_value = []
        self.pr.return_value = pr(isDraft=False)
        self.git.return_value = response(SHA)
        self.api.return_value = t.pr_url(27)

        def fake_git(*args, **kwargs):
            if args[0] == "rev-list":
                return response("1")
            if args[0] == "log":
                return response("ci: update workflow")
            return response(SHA)

        self.git.side_effect = fake_git
        self.assertEqual(t.main(["pr", "--no-track"]), 0)
        self.links.assert_called_once()
        self.assertIn("Refs #12", next(a for a in self.api.call_args.args if a.startswith("--body=")))
        self.snapshot.assert_not_called()

    def test_no_track_never_accesses_project(self):
        self.pr.side_effect = [pr(), pr(), pr(isDraft=False)]
        self.assertEqual(t.main(["ready", "--no-track"]), 0)
        self.snapshot.assert_not_called()

    def test_new_pr_from_commits(self):
        self.open.return_value = []
        self.git.return_value = response("ci: second change\nci: first change\n")
        create = self.stub(t, "create_pr", 0)
        self.assertEqual(t.main(["pr", "--check"]), 0)
        args = create.call_args.args[0]
        self.assertEqual(args.title, "ci: second change")
        self.assertEqual(args.summary, ["ci: first change", "ci: second change"])
        self.assertTrue(args.track)
        self.assertIn("passed", args.test[0])
        self.assertFalse(args.closes)

    def test_legacy_options_keep_existing_permissions(self):
        create = self.stub(t, "create_pr", 0)
        self.assertEqual(t.main(["pr", "12", "--title", "Test", "--summary", "Change"]), 0)
        self.assertFalse(create.call_args.args[0].track)

    def test_tests_failure_stops_push(self):
        self.current.update(headRefOid=OLDER)
        self.verify.return_value = 1
        self.assertEqual(t.main(["pr", "--check"]), 1)
        self.git.assert_not_called()
        self.api.assert_not_called()

    def test_pr_update_no_force(self):
        self.pr.side_effect = [pr(headRefOid=OLDER), pr(headRefOid=OLDER), pr(), pr(), pr()]
        t.remote_head.side_effect = [OLDER, SHA]
        self.assertEqual(t.main(["pr", "--check"]), 0)
        self.git.assert_called_once_with("push", "origin", f"{SHA}:refs/heads/{BRANCH}", live=True)
        self.verify.assert_called_once()
        self.assertTrue(all(c.args[:2] == ("project", "item-edit") for c in self.api.call_args_list))

    def test_skip_missing_cards_then_retry(self):
        cards = self.snapshot.return_value
        self.snapshot.side_effect = [[], [], cards, cards, cards, cards, cards]
        with patch.object(w.time, "sleep") as sleep:
            self.assertEqual(w.track(pr(), 12, wait=True, yes=True), 0)
            self.assertEqual(sleep.call_count, 2)

    def test_no_force_on_divergence_or_remote_change(self):
        self.current.update(headRefOid=OLDER)
        t.is_ancestor.return_value = False
        self.assertEqual(t.main(["pr"]), 1)
        t.is_ancestor.return_value = True
        self.assertEqual(t.main(["pr"]), 1)
        self.git.assert_not_called()

    def test_preview_skip_checks_and_push(self):
        self.current.update(headRefOid=OLDER)
        self.assertEqual(t.main(["pr", "--check", "--preview"]), 0)
        self.verify.assert_not_called()
        self.api.assert_not_called()
        self.git.assert_not_called()

    def test_finish_refuses_draft_or_changes_requested(self):
        self.assertEqual(t.main(["finish"]), 1)
        self.current.update(isDraft=False, reviewDecision="CHANGES_REQUESTED")
        self.assertEqual(t.main(["finish"]), 1)
        self.api.assert_not_called()

    def test_finish_declined_or_preview(self):
        self.current.update(isDraft=False)
        self.assertEqual(t.main(["finish", "--preview"]), 0)
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="yes"):
            self.assertEqual(t.main(["finish"]), 1)
        self.api.assert_not_called()

    def test_finish_pins_sha_and_verifies_before_cleanup(self):
        ready = pr(isDraft=False)
        self.pr.side_effect = [ready, ready, pr(state="MERGED", isDraft=False, mergeCommit={"oid": MERGE})]
        self.stub(t, "require_passing_checks")
        self.stub(w, "wait_for_push")
        clean = self.stub(t, "cleanup", 0)
        with patch.object(sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="MERGE 27"):
            self.assertEqual(t.main(["finish"]), 0)
        self.api.assert_called_once_with("pr", "merge", "27", "--repo", t.REPOSITORY,
                                         "--merge", "--match-head-commit", SHA)
        w.wait_for_push.assert_called_once()
        clean.assert_called_once()

    def test_post_merge_failure_keeps_topic(self):
        self.current.update(isDraft=False, state="MERGED", mergeCommit={"oid": MERGE})
        self.stub(w, "wait_for_push").side_effect = t.ToolError("CI incomplete")
        clean = self.stub(t, "cleanup")
        self.assertEqual(t.main(["finish", "27"]), 1)
        self.api.assert_not_called()
        clean.assert_not_called()


class LinkAndPushTests(unittest.TestCase):
    def reply(self, **overrides):
        data = pr()
        data["closingIssuesReferences"] = dict(totalCount=1, nodes=[dict(url=t.issue_url(12))],
                                               pageInfo={"hasNextPage": False})
        data.update(overrides)
        return json.dumps({"data": {"repository": {"pullRequest": data}}})

    def test_graphql_exact_url(self):
        with patch.object(t, "gh", return_value=self.reply()) as request:
            self.assertEqual(w.closing_links(pr()), {t.issue_url(12).lower()})
            self.assertIn("number=27", request.call_args.args)

    def test_stale_and_truncated_links(self):
        partial = dict(totalCount=1, nodes=[], pageInfo={"hasNextPage": True})
        for result in (self.reply(headRefOid=OLDER), self.reply(closingIssuesReferences=partial),
                       json.dumps({"errors": [{}]})):
            with patch.object(t, "gh", return_value=result), self.assertRaises(t.ToolError):
                w.closing_links(pr())

    def test_wait_for_exact_sha(self):
        merged = pr(state="MERGED", isDraft=False, mergeCommit={"oid": MERGE})
        api = [{"total_count": 0, "workflow_runs": []},
               {"total_count": 1, "workflow_runs": [{"id": 7, "status": "completed"}]}]
        with patch.object(github_admin, "get", side_effect=api) as get, patch.object(w.time, "sleep"), \
             patch.object(t, "require_merged_push") as checked:
            w.wait_for_push(merged, 2)
            self.assertEqual(get.call_args.kwargs["head_sha"], MERGE)
            checked.assert_called_once_with(merged)

    def test_wait_timeout(self):
        merged = pr(state="MERGED", isDraft=False, mergeCommit={"oid": MERGE})
        with patch.object(github_admin, "get", return_value={"total_count": 0, "workflow_runs": []}), \
             self.assertRaises(t.ToolError):
            w.wait_for_push(merged, 1)


class RealLocalCommit(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        for key in list(os.environ):
            if key.startswith("GIT_"):
                del os.environ[key]
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(t, "ROOT", root))
        self.enterContext(patch.object(w, "on_topic", return_value=TOPIC))
        t.git("init", "--quiet", "-b", BRANCH)
        t.git("config", "user.name", "Offline")
        t.git("config", "user.email", "offline@example.invalid")
        t.git("config", "commit.gpgSign", "false")
        t.git("config", "core.hooksPath", str(root / "empty-hooks"))
        t.git("commit", "--allow-empty", "-m", "baseline")
        self.before = w.head()
        self.path = root / "example.txt"
        self.path.write_text("test\n", encoding="utf-8", newline="\n")
        t.git("add", "example.txt")
        # Capture the temporary commit output instead of printing it as user work.
        real_git = t.git
        self.enterContext(patch.object(t, "git", side_effect=lambda *a, **kw: real_git(*a, **dict(kw, live=False))))
        self.args = t.parser().parse_args(["pr", "-m", "test: stage checked files", "--yes"])

    def test_staged_only(self):
        self.assertTrue(w.commit_staged(self.args, BRANCH, self.before))
        self.assertNotEqual(w.head(), self.before)
        self.assertEqual(t.git("log", "-1", "--format=%s").stdout.strip(), self.args.message)

    def test_preview_keeps_index_and_head(self):
        self.args.preview = True
        prior = w.staged_change()
        self.assertFalse(w.commit_staged(self.args, BRANCH, self.before))
        self.assertEqual(w.staged_change(), prior)
        self.assertEqual(w.head(), self.before)

    def test_untracked_files_never_staged_automatically(self):
        (self.path.parent / "private.txt").write_text("private", encoding="utf-8")
        with self.assertRaises(t.ToolError):
            w.commit_staged(self.args, BRANCH, self.before)
        self.assertEqual(w.head(), self.before)
        self.assertNotIn("private", t.git("ls-files").stdout)

    def test_modified_index_during_prompt(self):
        self.args.yes = False

        def change(_question):
            self.path.write_text("different\n", encoding="utf-8", newline="\n")
            t.git("add", self.path.name)
            return True

        with patch.object(t, "confirm", side_effect=change), self.assertRaises(t.ToolError):
            w.commit_staged(self.args, BRANCH, self.before)
        self.assertEqual(w.head(), self.before)


if __name__ == "__main__":
    unittest.main()
