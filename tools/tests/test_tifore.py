"""Offline checks for personal forks, publication guards and local-only operations."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tifore as t
import tifore_workflow as w


FORK = w.Source("alice/tifore", "Alice")
BRANCH = "docs/12-document-setup"
ISSUE = dict(number=12, title="Document setup", state="OPEN", labels=[{"name": "documentation"}])


def response(value=""):
    return subprocess.CompletedProcess([], 0, stdout=value)


def entry():
    return dict(number=42, user={"login": "Alice"}, state="open", draft=True,
                head=dict(repo={"full_name": FORK.repo}, ref=BRANCH, sha="a"*40),
                base=dict(repo={"full_name": t.REPOSITORY}, ref="develop"))


class PublicCommands(unittest.TestCase):
    def test_exact_commands(self):
        actions = t.parser()._subparsers._group_actions[0].choices
        self.assertEqual(set(actions), {"setup", "doctor", "issue", "issues", "status", "pr",
                                        "start", "check", "verify", "build", "test", "format", "ready", "cleanup"})
        for key in ("ready", "pr", "verify", "check"):
            flags = actions[key]._option_string_actions.keys()
            self.assertLessEqual(set(flags), {"-h", "--help", "-m", "--message", "--title", "--summary",
                                               "--test", "--check", "--draft", "--preview", "--yes",
                                               "--offline", "--format", "--tools-only", "--full"})

    def test_no_argument_is_local(self):
        with patch.object(t, "check_repository"), patch.object(t, "gh") as gh, \
             patch.object(t, "git", side_effect=[response("develop"), response()]):
            self.assertEqual(t.main([]), 0)
            gh.assert_not_called()

    def test_check_is_always_local(self):
        for args in (["check"], ["check", "--offline"], ["verify","--full"]):
            with patch.object(t, "run", return_value=response()) as run:
                self.assertEqual(t.main(args), 0)
                self.assertEqual(run.call_args.args[2:], ("tools/verify.py", "--full"))

    def test_optional_tools_do_not_require_login(self):
        def probe(*values):
            if values[0] != "git":
                raise t.ToolError("optional")
            return "Git"
        with patch.object(t, "version_command", side_effect=probe), patch.object(t, "check_repository"), \
             patch.object(t, "run") as run:
            self.assertEqual(t.main(["doctor"]), 0)
            run.assert_not_called()

    def test_setup_preview_keeps_alias(self):
        with patch.object(t, "check_repository"), patch.object(t, "git", return_value=response()) as git:
            self.assertEqual(t.main(["setup", "--preview"]), 0)
            git.assert_called_once_with("config", "--get-all", "alias.tifore", check=False)

    def test_setup_preserves_different_alias(self):
        with patch.object(t, "check_repository"), patch.object(t, "git", return_value=response("other")) as git:
            self.assertEqual(t.main(["setup", "--yes"]), 1)
            self.assertEqual(git.call_count, 1)

    def test_build_and_test(self):
        with patch.object(t, "check_repository"), patch.object(t, "run") as run, \
             patch.dict(os.environ, {"TIFORE_CMAKE":"cmake"}):
            self.assertEqual(t.main(["test", "--release"]), 0)
            self.assertEqual(run.call_count, 3)
            self.assertIn("-DCMAKE_BUILD_TYPE=Release", run.call_args_list[0].args)
            self.assertIn("--no-tests=error", run.call_args.args)
            run.reset_mock()
            self.assertEqual(t.main(["build"]), 0)
            self.assertEqual(run.call_count, 2)

    def test_format_does_not_edit_by_default(self):
        with patch.object(t, "check_repository"), patch.object(t, "git", return_value=response("compiler/src/main.cpp\0")), \
             patch.object(t, "run", return_value=response()) as run:
            self.assertEqual(t.main(["format"]), 0)
            self.assertIn("--dry-run", run.call_args.args)
            self.assertEqual(t.main(["format", "--apply"]), 0)
            self.assertIn("-i", run.call_args.args)

    def test_issue_selection(self):
        with patch.object(t,"issues",return_value=0) as listing, patch.object(t,"issue",return_value=0) as detail:
            self.assertEqual(t.main(["issues"]), 0)
            self.assertEqual(t.main(["issue", "12"]), 0)
            listing.assert_called_once()
            self.assertEqual(detail.call_args.args[0].number, 12)

    def test_branch_from_labels(self):
        with patch.object(t, "topic_config", return_value={"prefix":"docs/", "startPoint":"develop"}):
            self.assertEqual(t.branch_plan(ISSUE)[2], BRANCH)
        self.assertEqual(t.slugify("Écrire le lexer"), "ecrire-le-lexer")
        with self.assertRaises(t.ToolError):
            t.branch_plan(dict(ISSUE, state="CLOSED"))

    def test_issue_reference_is_optional(self):
        self.assertIn("Refs #12", t.build_pr_body(12, ["Summary"], []))
        self.assertNotIn("Refs #", t.build_pr_body(None, ["Summary"], []))
        self.assertIsNone(t.pr_issue_number("example", None))
        with self.assertRaises(t.ToolError):
            t.pr_issue_number("12-one", 13)
        for text in ["Fixes #12", "closes Tifore/tifore#2", "test\nRefs #2", ""]:
            with self.assertRaises(t.ToolError):
                t.build_pr_body(None, [text], [])


class ForkChecks(unittest.TestCase):
    def test_transport(self):
        for url in ("git@github.com:Alice/Tifore.git", "https://github.com/alice/tifore/",
                    "ssh://git@github.com/alice/tifore.git"):
            self.assertEqual(w.remote_name(url), FORK.repo)
        for url in ("https://github.com.evil.example/alice/tifore", "https://x@github.com/alice/tifore",
                    "file:///tmp/tifore", "https://github.com/a/../r", "https://github.com/a/.."):
            with self.assertRaises(t.ToolError):
                w.remote_name(url)

    def test_differing_push_url_rejected(self):
        with patch.object(t, "git", side_effect=[response(w.UPSTREAM), response("git@github.com:Bob/tifore")]), \
             self.assertRaises(t.ToolError):
            w.origin()

    def test_multiple_urls_rejected(self):
        with patch.object(t, "git", return_value=response(w.UPSTREAM+"\n"+w.UPSTREAM)), self.assertRaises(t.ToolError):
            w.origin()

    def test_wrong_fetch_rewrite(self):
        with patch.object(t, "git", return_value=response("git@github.com:Bob/tifore")) as git, \
             self.assertRaises(t.ToolError):
            w.fetch_base()
        self.assertEqual(git.call_count, 1)

    def source(self, **overrides):
        data = dict(full_name="Alice/tifore", fork=True, permissions={"push":True},
                    parent={"full_name":t.REPOSITORY}, owner=dict(type="User",login="Alice"))
        with patch.object(w,"origin",return_value=FORK.repo), patch.object(t,"require_auth"), \
             patch.object(w,"api",side_effect=[{"login":"Alice"}, dict(data, **overrides)]):
            return w.source(write=True)

    def test_verified_fork(self):
        self.assertEqual(self.source(), FORK)
        self.assertEqual(FORK.head(BRANCH), "Alice:"+BRANCH)

    def test_block_unrelated_origin(self):
        for opts in (dict(fork=False), dict(parent={"full_name":"another/tifore"}),
                     dict(permissions={"push":False}), dict(archived=True), dict(full_name="other/tifore"),
                     dict(owner=dict(type="Organization",login="Alice")), dict(owner=dict(type="User",login="Bob"))):
            with self.subTest(opts=opts), self.assertRaises(t.ToolError):
                self.source(**opts)

    def test_writable_upstream(self):
        data = dict(full_name=t.REPOSITORY, fork=False, permissions={"push":True})
        with patch.object(w,"origin",return_value=t.REPOSITORY.lower()), patch.object(t,"require_auth"), \
             patch.object(w,"api",side_effect=[{"login":"Alice"}, data]):
            self.assertEqual(w.source(write=True).head(BRANCH), BRANCH)

    def test_different_author_base_or_fork(self):
        for field in ("author", "ref", "head", "base", "multiple"):
            row = entry()
            if field == "author":
                row["user"]["login"] = "Bob"
            elif field == "ref":
                row["base"]["ref"] = "main"
            elif field != "multiple":
                row[field]["repo"]["full_name"] = "unrelated/tifore"
            with patch.object(w,"api", return_value=[row]*(2 if field=="multiple" else 1)), self.assertRaises(t.ToolError):
                w.pull_request(FORK, BRANCH)

    def test_exact_pr_and_filter(self):
        with patch.object(w,"api",return_value=[entry()]) as api:
            self.assertEqual(w.pull_request(FORK, BRANCH), w.Pull(42,"a"*40,True))
            self.assertIn("alice%3Adocs%2F12-document-setup",api.call_args.args[0])


class LocalGit(unittest.TestCase):
    """Use only local disposable repositories. No credential, server or network."""
    def setUp(self):
        self.enterContext(patch.dict(os.environ))
        for key in list(os.environ):
            if key.startswith("GIT_"):
                del os.environ[key]
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")
        # Match tifore.ROOT even when TEMP uses a short Windows name or a symlink.
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)
        self.work = root/"local"
        self.work.mkdir()
        self.bare = root/"fork.git"
        shutil.copyfile(t.ROOT/".gitflow", self.work/".gitflow")
        self.enterContext(patch.object(t,"ROOT",self.work))
        t.git("init","-q","-b","develop")
        # Negative tests must not pass just because the checkout itself is invalid.
        t.check_repository()
        t.git("config","user.name","Offline")
        t.git("config","user.email","offline@example.invalid")
        t.git("config","core.hooksPath",str(root/"empty-hooks"))
        t.git("add",".gitflow")
        t.git("commit","-qm","base")
        self.base = w.head()
        t.git("init","-q","--bare",str(self.bare))
        t.git("remote","add","origin",str(self.bare))
        self.source = self.enterContext(patch.object(w,"source",return_value=FORK))
        self.enterContext(patch.object(w,"origin",return_value=FORK.repo))
        self.fetch = self.enterContext(patch.object(w,"fetch_base",return_value=self.base))
        self.enterContext(patch.object(t,"get_issue",return_value=ISSUE))
        self.pulls = self.enterContext(patch.object(w,"pull_request", return_value=None))
        self.gh = self.enterContext(patch.object(t,"gh",return_value="https://github.com/Tifore/tifore/pull/42"))
        self.verify = self.enterContext(patch.object(t,"verify",return_value=0))
        original = t.git

        def local(*args, **kw):
            # Unix CI exercises real file transport. Windows can run without MSYS sh.
            if os.name == "nt" and args[0] in ("push", "ls-remote"):
                if args[0] == "push":
                    self.assertEqual(args[:2], ("push", "origin"))
                    sha, ref = args[2].split(":")
                    self.assertEqual(ref, "refs/heads/" + BRANCH)
                    self.assertEqual(sha, w.head())
                    return original("update-ref", "refs/test/" + BRANCH, sha)
                self.assertEqual(args, ("ls-remote", "--heads", "origin", "refs/heads/" + BRANCH))
                result = original("rev-parse", "--verify", "refs/test/" + BRANCH, check=False)
                return response("" if result.returncode else result.stdout.strip() + "\t" + args[-1])
            return original(*args, **dict(kw, live=False))

        self.enterContext(patch.object(t, "git", side_effect=local))
        self.path = self.work/"example.txt"

    def stage(self):
        t.git("switch","-c",BRANCH)
        self.path.write_text("test\n", encoding="utf-8", newline="\n")
        t.git("add","example.txt")

    def test_open_then_update(self):
        self.stage()
        self.assertEqual(t.main(["pr","-m","docs: clarify setup","--draft","--check","--yes"]),0)
        self.assertEqual(t.remote_head(BRANCH), w.head())
        cmd = self.gh.call_args.args
        self.assertEqual(cmd[cmd.index("--head")+1],"Alice:"+BRANCH)
        self.assertEqual(cmd[cmd.index("--base")+1],"develop")
        self.assertIn("--draft",cmd)
        self.assertIn("Refs #12",str(cmd))
        self.assertNotIn("--milestone",str(cmd))
        self.verify.assert_called_once()
        self.pulls.return_value=w.Pull(42,w.head(),True)
        t.git("commit","--allow-empty","-qm","second")
        self.assertEqual(t.main(["pr","--yes"]),0)
        self.assertEqual(w.head(),t.remote_head(BRANCH))
        self.gh.assert_called_once()

    def test_start_then_cancel(self):
        self.assertEqual(t.main(["start","12","--preview"]),0)
        self.fetch.assert_not_called()
        self.assertEqual(t.main(["start","12","--yes"]),0)
        self.assertEqual(w.topic(),BRANCH)
        self.assertEqual(w.head(),self.base)

    def test_bad_selection_no_commit(self):
        self.stage()
        (self.work/"extra.txt").write_text("private",encoding="utf-8")
        self.assertEqual(t.main(["pr","-m","test","--yes"]),1)
        self.assertEqual(w.head(),self.base)

    def test_preview_keeps_index(self):
        self.stage()
        staged=w.staged_change()
        self.assertEqual(t.main(["pr","-m","docs: change","--preview"]),0)
        self.assertEqual(w.head(),self.base)
        self.assertEqual(w.staged_change(),staged)
        self.gh.assert_not_called()
        self.fetch.assert_not_called()

    def test_failed_checks_leave_only_local_commit(self):
        self.stage()
        self.verify.return_value=1
        self.assertEqual(t.main(["pr","-m","docs: change","--check","--yes"]),1)
        self.assertNotEqual(w.head(),self.base)
        self.assertIsNone(t.remote_head(BRANCH))
        self.gh.assert_not_called()

    def test_ready_only_own_exact_draft(self):
        t.git("switch","-c",BRANCH)
        self.pulls.return_value=w.Pull(42,"b"*40,True)
        self.assertEqual(t.main(["ready","--yes"]),1)
        self.pulls.return_value=w.Pull(42,w.head(),True)
        self.assertEqual(t.main(["ready","--preview"]),0)
        self.gh.assert_not_called()
        self.assertEqual(t.main(["ready","--yes"]),0)
        self.gh.assert_called_once_with("pr","ready","42","--repo",t.REPOSITORY)

    def test_cleanup_rejects_missing_or_unmerged(self):
        t.git("switch","-c",BRANCH)
        t.git("commit","--allow-empty","-qm","new")
        self.assertEqual(t.main(["cleanup","--yes"]),1)
        self.pulls.return_value=w.Pull(42,w.head(),False)
        self.assertEqual(t.main(["cleanup","--yes"]),1)
        self.assertTrue(t.branch_exists(BRANCH))

    def test_cleanup_no_remote_deletion(self):
        t.git("switch","-c",BRANCH)
        t.git("commit","--allow-empty","-qm","new")
        verified=w.head()
        t.git("push","origin",f"{verified}:refs/heads/{BRANCH}")
        self.fetch.return_value=verified
        self.pulls.return_value=w.Pull(42,verified,False)
        self.assertEqual(t.main(["cleanup","--preview"]),0)
        self.assertTrue(t.branch_exists(BRANCH))
        self.assertEqual(t.main(["cleanup","--yes"]),0)
        self.assertFalse(t.branch_exists(BRANCH))
        self.assertEqual(t.remote_head(BRANCH),verified)
        self.assertEqual(t.git("branch","--show-current").stdout.strip(),"develop")


if __name__ == "__main__":
    unittest.main()
