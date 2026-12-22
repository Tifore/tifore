"""Offline tests of the Tifore helper's decisions; no GitHub credentials needed."""

import argparse
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tifore


def result(text="", code=0):
    return subprocess.CompletedProcess([], code, stdout=text, stderr="")


def example_issue(state="OPEN", labels=("ci", "testing", "maintenance")):
    return {"number": 12, "title": "Automate pull request and issue lifecycle", "state": state,
            "labels": [{"name": label} for label in labels], "milestone": {"title": "Infrastructure"}}


class ToolTests(unittest.TestCase):
    def test_slug_sanitizes_issue_title(self):
        self.assertEqual(tifore.slugify("Écrire le lexer; $(echo bad)"), "ecrire-le-lexer-echo-bad")
        self.assertEqual(tifore.slugify("!!!"), "work")
        self.assertLessEqual(len(tifore.slugify("name " * 100)), 60)

    def test_version_rejects_legacy_and_old_next(self):
        for version in ("1.12.3 (AVH Edition)", "2.0.0 (git-flow-next)", "2.1.0 (git-flow-next)"):
            with self.subTest(version=version), patch.object(tifore, "git", return_value=result(version)):
                if version.startswith("2.1"):
                    self.assertEqual(tifore.flow_version(), version)
                else:
                    with self.assertRaises(tifore.ToolError):
                        tifore.flow_version()

    def test_closed_issue_rejected_before_config_change(self):
        with patch.object(tifore, "git") as git:
            with self.assertRaises(tifore.ToolError):
                tifore.branch_plan(example_issue(state="CLOSED"))
            git.assert_not_called()

    def test_topic_and_override(self):
        def config(*args, **kwargs):
            _, prefix, key = args[-1].split(".", 2)
            topic, field = key.split(".")
            return result({"type": "topic", "parent": "develop", "startPoint": "develop", "prefix": topic + "/"}[field])
        with patch.object(tifore, "git", side_effect=config):
            self.assertEqual(tifore.branch_plan(example_issue())[2], "ci/12-automate-pull-request-and-issue-lifecycle")
            self.assertEqual(tifore.branch_plan(example_issue(), "chore")[2], "chore/12-automate-pull-request-and-issue-lifecycle")

    def test_preview_setup_is_read_only(self):
        with patch.object(tifore, "check_repository"), patch.object(tifore, "flow_version"), \
             patch.object(tifore, "flow_status", return_value=False), patch.object(tifore, "git", return_value=result(code=1)) as git:
            self.assertEqual(tifore.setup(argparse.Namespace(preview=True, yes=False)), 0)
            git.assert_called_once_with("config", "--get-all", "alias.tifore", check=False)

    def test_setup_preserves_existing_alias(self):
        with patch.object(tifore, "check_repository"), patch.object(tifore, "flow_version"), \
             patch.object(tifore, "git", return_value=result("!existing\n")) as git:
            with self.assertRaises(tifore.ToolError):
                tifore.setup(argparse.Namespace(preview=False, yes=True))
            git.assert_called_once_with("config", "--get-all", "alias.tifore", check=False)

    def test_working_tree_protection(self):
        with patch.object(tifore, "git", return_value=result(" M README.md\n")):
            with self.assertRaises(tifore.ToolError):
                tifore.require_clean()

    def test_forks_fail_closed_for_start(self):
        with patch.object(tifore, "git", return_value=result("https://github.com/alice/tifore.git\n")):
            with self.assertRaises(tifore.ToolError):
                tifore.check_origin()

    def test_start_preview_no_git_writes(self):
        with patch.object(tifore, "check_repository"), patch.object(tifore, "check_origin"), \
             patch.object(tifore, "flow_version"), patch.object(tifore, "require_flow_sync"), \
             patch.object(tifore, "get_issue", return_value=example_issue()), \
             patch.object(tifore, "branch_plan", return_value=("ci", "12-example", "ci/12-example", "develop")), \
             patch.object(tifore, "require_clean"), patch.object(tifore, "branch_exists", return_value=False), \
             patch.object(tifore, "git") as git:
            self.assertEqual(tifore.start(argparse.Namespace(number=12, type=None, preview=True, yes=False)), 0)
            git.assert_not_called()

    def test_start_does_not_overwrite_published_branch(self):
        with patch.object(tifore, "check_repository"), patch.object(tifore, "check_origin"), \
             patch.object(tifore, "flow_version"), patch.object(tifore, "require_flow_sync"), \
             patch.object(tifore, "get_issue", return_value=example_issue()), \
             patch.object(tifore, "branch_plan", return_value=("ci", "12-example", "ci/12-example", "develop")), \
             patch.object(tifore, "require_clean"), patch.object(tifore, "branch_exists", return_value=False), \
             patch.object(tifore, "git", return_value=result("abc refs/heads/ci/12-example")) as git:
            with self.assertRaises(tifore.ToolError):
                tifore.start(argparse.Namespace(number=12, type=None, preview=False, yes=True))
            git.assert_called_once_with("ls-remote", "--heads", "origin", "refs/heads/ci/12-example")


class PullRequestTests(unittest.TestCase):
    def setUp(self):
        self.branch = "chore/12-example"
        self.head = "a" * 40
        self.args = argparse.Namespace(number=None, title="chore: improve tools",
                                       summary=["Add guided PR creation"], test=["Offline tests passed"],
                                       closes=False, draft=False, preview=False, yes=True)
        for name, value in (("check_repository", None), ("check_origin", None),
                            ("require_publish_origin", None), ("flow_version", None),
                            ("require_flow_sync", None), ("require_clean", None),
                            ("current_topic", ("chore", "12-example", self.branch, "develop")),
                            ("get_issue", example_issue()), ("open_prs", []),
                            ("default_branch", "develop")):
            mock = patch.object(tifore, name, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)
        self.git = patch.object(tifore, "git", side_effect=self.git_call)
        self.git_mock = self.git.start()
        self.addCleanup(self.git.stop)
        self.gh = patch.object(tifore, "gh", return_value="https://github.com/Tifore/tifore/pull/42")
        self.gh_mock = self.gh.start()
        self.addCleanup(self.gh.stop)
        self.remote = patch.object(tifore, "remote_head", side_effect=[None, None, self.head])
        self.remote_mock = self.remote.start()
        self.addCleanup(self.remote.stop)

    def git_call(self, *args, **kwargs):
        if args == ("rev-parse", "HEAD"):
            return result(self.head)
        if args[:2] == ("rev-list", "--count"):
            return result("1")
        if args[0] in ("fetch", "flow"):
            return result()
        raise AssertionError(f"Unexpected git command: {args}")

    def test_inferred_issue_and_conflict(self):
        self.assertEqual(tifore.pr_issue_number("12-example", None), 12)
        self.assertEqual(tifore.pr_issue_number("developer-workflow", 12), 12)
        with self.assertRaises(tifore.ToolError):
            tifore.pr_issue_number("12-example", 13)
        with self.assertRaises(tifore.ToolError):
            tifore.pr_issue_number("developer-workflow", None)

    def test_body_default_reference_and_honest_tests(self):
        body = tifore.build_pr_body(12, ["Change"], [], False)
        self.assertIn("Refs #12", body)
        self.assertNotIn("Closes", body)
        self.assertIn("Not run", body)
        self.assertIn("Closes #12", tifore.build_pr_body(12, ["Change"], ["Tests"], True))
        for bad in ["Fixes #13", "closes:#2", "Resolve Tifore/tifore#2", "Closes https://github.com/Tifore/tifore/issues/2", "A\nCloses #13"]:
            with self.subTest(bad=bad), self.assertRaises(tifore.ToolError):
                tifore.build_pr_body(12, [bad], [], False)

    def test_preview_never_fetches_publishes_or_calls_pr_create(self):
        self.args.preview = True
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.git_mock.assert_called_once_with("rev-parse", "HEAD")
        self.gh_mock.assert_not_called()
        self.require_clean.assert_not_called()

    def test_publish_and_create_with_inherited_milestone(self):
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.git_mock.assert_any_call("flow", "publish", "--no-push-option", live=True)
        self.gh_mock.assert_called_once_with(
            "pr", "create", "--repo", tifore.REPOSITORY, "--base", "develop",
            "--head", self.branch, "--title=" + self.args.title,
            "--body=" + tifore.build_pr_body(12, self.args.summary, self.args.test, False),
            "--milestone=Infrastructure")

    def test_already_published_can_resume_without_republishing(self):
        self.remote_mock.side_effect = [self.head, self.head, self.head]
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.assertFalse(any(call.args[:2] == ("flow", "publish") for call in self.git_mock.call_args_list))

    def test_remote_difference_stops_without_writes(self):
        self.remote_mock.side_effect = ["b" * 40]
        with self.assertRaises(tifore.ToolError):
            tifore.create_pr(self.args)
        self.git_mock.assert_called_once_with("rev-parse", "HEAD")
        self.gh_mock.assert_not_called()

    def test_existing_pr_is_not_duplicated_or_edited(self):
        self.open_prs.return_value = [{"url": "https://github.com/Tifore/tifore/pull/42", "baseRefName": "develop"}]
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.git_mock.assert_not_called()
        self.gh_mock.assert_not_called()

    def test_closure_requires_default_branch_and_non_draft(self):
        self.args.closes = True
        self.default_branch.return_value = "main"
        with self.assertRaises(tifore.ToolError):
            tifore.create_pr(self.args)
        self.args.draft = True
        self.default_branch.return_value = "develop"
        with self.assertRaises(tifore.ToolError):
            tifore.create_pr(self.args)
        self.git_mock.assert_not_called()
        self.gh_mock.assert_not_called()

    def test_draft_flag_and_closure_flag(self):
        self.args.draft = True
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.assertIn("--draft", self.gh_mock.call_args.args)
        self.args.draft = False
        self.args.closes = True
        self.remote_mock.side_effect = [self.head, self.head, self.head]
        self.assertEqual(tifore.create_pr(self.args), 0)
        self.assertIn("Closes #12", next(arg for arg in self.gh_mock.call_args.args if arg.startswith("--body=")))

    def test_no_commits_never_publishes(self):
        original = self.git_call
        self.git_mock.side_effect = lambda *a, **k: result("0") if a[:2] == ("rev-list", "--count") else original(*a, **k)
        with self.assertRaises(tifore.ToolError):
            tifore.create_pr(self.args)
        self.assertFalse(any(call.args[:2] == ("flow", "publish") for call in self.git_mock.call_args_list))
        self.gh_mock.assert_not_called()

    def test_cancel_does_not_fetch_or_publish(self):
        self.args.yes = False
        with patch.object(tifore, "confirm", return_value=False):
            self.assertEqual(tifore.create_pr(self.args), 0)
        self.git_mock.assert_called_once_with("rev-parse", "HEAD")
        self.gh_mock.assert_not_called()

    def test_changed_milestone_aborts(self):
        revised = example_issue()
        revised["milestone"] = {"title": "Changed"}
        self.get_issue.side_effect = [example_issue(), revised]
        with self.assertRaises(tifore.ToolError):
            tifore.create_pr(self.args)
        self.gh_mock.assert_not_called()
        self.assertFalse(any(call.args[0] == "fetch" for call in self.git_mock.call_args_list))


class PublishRemoteTests(unittest.TestCase):
    def test_rejects_noncanonical_push_url(self):
        with patch.object(tifore, "git", side_effect=[
                result(code=1), result("https://github.com/Tifore/tifore.git"),
                result("https://github.com/someone/other.git")]):
            with self.assertRaises(tifore.ToolError):
                tifore.require_publish_origin()

    def test_rejects_configured_alternate_flow_remote(self):
        with patch.object(tifore, "git", return_value=result("other")):
            with self.assertRaises(tifore.ToolError):
                tifore.require_publish_origin()


if __name__ == "__main__":
    unittest.main()
