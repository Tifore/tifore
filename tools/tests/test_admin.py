"""Fixtures model optional API fields and missing privileges. No live GitHub access."""

import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import github_admin as admin
import github_audit as audit
import tifore

SHA = "1" * 40


def app(**extra):
    fixture = dict(id=45, account={"login": "Tifore"}, app_id=7, app_slug=audit.APP_NAME,
                   permissions=dict(audit.REQUIRED), repository_selection="selected")
    return dict(fixture, **extra)


def public_app(**extra):
    fixture = dict(id=7, slug=audit.APP_NAME, client_id="fixture", owner={"login": "Tifore"})
    return dict(fixture, **extra)


def capture(function, *args):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        function(*args)
    return out.getvalue()


class AppAudit(unittest.TestCase):
    def test_exact_client(self):
        api = Mock()
        item = app(client_id="fixture")
        self.assertEqual(audit.find_app("fixture", [item], api), ("matched", item))
        api.assert_not_called()

    def test_org_response_without_client_id(self):
        item = app()
        request = Mock(return_value=public_app())
        self.assertEqual(audit.find_app("fixture", [item], request), ("matched", item))
        request.assert_called_once_with("apps/" + audit.APP_NAME)

    def test_private_app_lookups_are_not_negative_evidence(self):
        result, candidate = audit.find_app("fixture", [app()], Mock(side_effect=RuntimeError()))
        self.assertEqual(result, "unverified identity")
        self.assertIsNotNone(candidate)

    def test_mismatch_and_unrelated_owners(self):
        self.assertEqual(audit.find_app("fixture", [app(client_id="other")], Mock())[0], "different client ID")
        for changed in ({"owner": {"login": "other"}}, {"id": 8}, {"slug": "other"}):
            self.assertEqual(audit.find_app("fixture", [app()], Mock(return_value=public_app(**changed)))[0],
                             "unverified identity")

    def test_multiple_candidates_are_ambiguous(self):
        result, item = audit.find_app("fixture", [app(), app(id=23)], Mock(side_effect=RuntimeError()))
        self.assertEqual(result, "ambiguous")
        self.assertIsNone(item)

    def test_unknown_organization_is_not_a_match(self):
        item = app(client_id="fixture", account={"login": "other"})
        self.assertEqual(audit.find_app("fixture", [item], Mock())[0], "no confirmed match")

    def test_private_values_stay_out_of_logs(self):
        values = [{"variables": [{"name": "TIFORE_PROJECT_APP_CLIENT_ID", "value": "CLIENT_HIDDEN"},
                                 {"name": "TIFORE_PROJECT_MODE", "value": "UNEXPECTED_HIDDEN"}]}]
        installs = [{"installations": [app(client_id="CLIENT_HIDDEN", suspended_at="yesterday",
                                          permissions={"metadata": "read", "contents": "write"})]}]
        result = capture(audit.inspect_app, Mock(side_effect=[values, installs]))
        self.assertNotIn("HIDDEN", result)
        self.assertIn("Permission differences", result)
        self.assertIn("active installation", result)
        self.assertIn("installations/45", result)

    def test_inventory_incomplete(self):
        response = [[{"variables": []}], [{"total_count": 2, "installations": [app()]}]]
        self.assertIn("Incomplete", capture(audit.inspect_app, Mock(side_effect=response)))

    def test_no_access_is_unknown(self):
        result = capture(audit.inspect_app, Mock(side_effect=RuntimeError()))
        self.assertEqual(result.count("[UNKNOWN]"), 2)

    def test_slug_is_not_a_url(self):
        api = Mock()
        audit.find_app("fixture", [app(app_slug="tifore-project-automation/../other")], api)
        api.assert_not_called()


class Workflows(unittest.TestCase):
    def test_absent_on_default_branch(self):
        request = Mock(side_effect=[[], [{"workflows": []}]])
        result = capture(audit.inspect_workflows, request, "develop")
        self.assertIn("pr-lifecycle.yml absent from develop", result)
        self.assertNotIn("UNKNOWN", result)
        self.assertEqual(request.call_count, 2)

    def test_manual_runs_never_count_as_scheduled(self):
        replies = [[{"type": "file", "name": "nightly-arm64.yml"}],
                   [{"workflows": []}], {"workflow_runs": [{"event": "workflow_dispatch"}]}]
        result = capture(audit.inspect_workflows, Mock(side_effect=replies), "main")
        self.assertIn("No scheduled runs visible", result)

    def test_real_schedule_includes_conclusion(self):
        replies = [[{"type": "file", "name": "retry-infrastructure.yml"}], [{"workflows": []}],
                   {"workflow_runs": [{"event": "schedule", "created_at": "today", "run_attempt": 2,
                                       "conclusion": "cancelled", "html_url": "https://example.invalid"}]}]
        result = capture(audit.inspect_workflows, Mock(side_effect=replies), "main")
        self.assertIn("cancelled attempt 2", result)


def state():
    return dict(branch="main", sha=SHA, protected=False, rulesets=[], effective=[])


def guarded():
    guard = dict(admin.ruleset("main"), source_type="Repository", source=admin.REPOSITORY,
                 id=28, bypass_actors=[])
    return dict(state(), protected=True, rulesets=[guard],
                effective=[dict(r, ruleset_id=28) for r in guard["rules"]])


def checks():
    rows = [dict(app={"slug": "github-actions", "id": 15368}, head_sha=SHA, name=name,
                 conclusion="success") for name in sorted(admin.CI_JOBS)]
    return dict(total_count=len(rows), check_runs=rows)


class Protection(unittest.TestCase):
    def setUp(self):
        self.green = self.enterContext(patch.object(admin, "green_push", return_value=True))
        self.get = self.enterContext(patch.object(admin, "get", return_value=checks()))

    def main_tree(self, path="README.md", **changes):
        root = "a" * 40
        tree = dict(sha=root, truncated=False, tree=[{"path": path}])
        self.get.side_effect = [dict(sha=SHA, tree={"sha": root}), dict(tree, **changes)]

    def test_main_with_failed_ci_cannot_bootstrap(self):
        self.green.return_value = False
        self.main_tree(".github/workflows/ci.yml")
        with self.assertRaisesRegex(ValueError, "already contains ci.yml"):
            admin.propose(state(), True)

    def test_incomplete_or_wrong_main_tree(self):
        self.green.return_value = False
        for changes in (dict(truncated=True), dict(sha="b" * 40), dict(tree=[])):
            self.main_tree(**changes)
            with self.assertRaisesRegex(ValueError, "Incomplete main tree"):
                admin.propose(state(), True)

    def test_bootstrap_main(self):
        self.main_tree()
        self.green.return_value = False
        proposed = admin.propose(state(), True)
        self.assertEqual({r["type"] for r in proposed["rules"]}, {"pull_request", "deletion", "non_fast_forward"})
        self.assertEqual(proposed["rules"][2]["parameters"]["required_approving_review_count"], 0)

    def test_no_bootstrap_for_develop_or_green_main(self):
        for current in (dict(state(), branch="develop"), state()):
            with self.assertRaises(ValueError):
                admin.propose(current, True)

    def test_main_after_promotion_only_adds_checks(self):
        desired = admin.propose(guarded())
        self.assertEqual([r["type"] for r in desired["rules"]], ["required_status_checks"])
        self.assertEqual(len(desired["rules"][0]["parameters"]["required_status_checks"]), 5)

    def test_forged_guard_and_other_rules_refused(self):
        for key, value in (("source", "elsewhere"), ("source_type", "Organization"),
                           ("bypass_actors", [{"actor_id": 1}]), ("enforcement", "disabled")):
            current = guarded()
            current["rulesets"][0][key] = value
            with self.assertRaises(ValueError):
                admin.propose(current)
        current = guarded()
        current["effective"].append({"ruleset_id": 31, "type": "deletion"})
        with self.assertRaises(ValueError):
            admin.propose(current)

    def test_no_second_guard(self):
        with self.assertRaises(ValueError):
            admin.propose(guarded(), True)

    def test_incomplete_or_wrong_checks(self):
        for key, value in (("head_sha", "d" * 40), ("conclusion", "skipped"), ("app", {"slug": "other"})):
            result = checks()
            result["check_runs"][0][key] = value
            self.get.return_value = result
            with self.assertRaises(ValueError):
                admin.propose(state())

    @patch.object(admin, "gh_api")
    @patch.object(admin, "inspect_branch")
    def test_read_only_and_refusal(self, inspect, request):
        inspect.return_value = state()
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(tempfile, "tempdir", tmp):
            admin.protect("main", False)
            self.assertEqual(len(list(Path(tmp).glob("*.json"))), 1)
            with patch("builtins.input", return_value="no"), self.assertRaises(ValueError):
                admin.protect("main", True)
        request.assert_not_called()

    @patch.object(admin, "gh_api")
    @patch.object(admin, "inspect_branch")
    def test_change_during_confirmation(self, inspect, request):
        inspect.side_effect = [state(), dict(state(), sha="2" * 40)]
        import tempfile
        with tempfile.TemporaryDirectory() as tmp, patch.object(tempfile, "tempdir", tmp):
            with patch("builtins.input", return_value="PROTECT main"), self.assertRaises(ValueError):
                admin.protect("main", True)
        request.assert_not_called()


class Helper(unittest.TestCase):
    @patch.object(tifore, "run")
    def test_verify_flags_and_exit_status(self, run):
        run.return_value = subprocess.CompletedProcess([], 3)
        self.assertEqual(tifore.main(["verify", "--full", "--github"]), 3)
        self.assertEqual(run.call_args.args[-2:], ("--full", "--github"))

    @patch.object(tifore, "run")
    def test_audit_alias(self, run):
        run.return_value = subprocess.CompletedProcess([], 0)
        self.assertEqual(tifore.main(["audit"]), 0)
        self.assertEqual(run.call_args.args[-2:], ("tools/github_admin.py", "audit"))

    def test_push_checked_on_exact_commit(self):
        with patch.object(admin, "green_push", return_value=False) as green, self.assertRaises(tifore.ToolError):
            tifore.require_merged_push(dict(baseRefName="develop", mergeCommit={"oid": SHA}))
        green.assert_called_once_with(admin.get, "develop", SHA)


if __name__ == "__main__":
    unittest.main()
