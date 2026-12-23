"""Release validations use mock GitHub responses only."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import release
from versions import source_version

SHA = "a" * 40
TAG = "v" + source_version(release.ROOT)
ENV = dict(GITHUB_REPOSITORY=release.REPOSITORY, GITHUB_REF="refs/heads/main",
           GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF_PROTECTED="true")


class Release(unittest.TestCase):
    def setUp(self):
        def ref(path):
            return {"ref": "refs/" + path.removeprefix("git/ref/"), "object": {"type": "commit", "sha": SHA}}
        self.api = Mock(side_effect=ref)
        self.green = self.enterContext(patch.object(release, "green_push", return_value=True))
        self.gh = self.enterContext(patch.object(release.subprocess, "check_output", return_value="[[]]"))
        self.create = self.enterContext(patch.object(release.subprocess, "run"))
        self.assets = self.enterContext(patch.object(release, "check_assets", return_value=["archive"]))

    def test_dry_run(self):
        release.finish(TAG, SHA, "assets", False, self.api, ENV)
        self.assets.assert_called_once()
        self.create.assert_not_called()

    def test_approval_is_required(self):
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, ENV)
        self.create.assert_not_called()

    def test_tag_mismatch(self):
        self.api.side_effect = lambda _: {"ref": "refs/tags/" + TAG, "object": {"type": "commit", "sha": "c" * 40}}
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, ENV)
        self.create.assert_not_called()

    def test_invalid_or_nightly_tag(self):
        for tag in ("junk", "v1.0", "v../main", TAG + "-nightly.20261222.1"):
            with self.assertRaises(ValueError):
                release.validate_candidate(tag, SHA, self.api)
        self.api.assert_not_called()

    def test_annotated_tag_requires_exact_target(self):
        tag_oid = "b" * 40
        ref = {"ref": "refs/tags/" + TAG, "object": {"type": "tag", "sha": tag_oid}}
        tag = {"tag": TAG, "sha": tag_oid, "object": {"type": "commit", "sha": SHA}}
        main = {"object": {"type": "commit", "sha": SHA}}
        self.api.side_effect = [ref, tag, main]
        self.assertEqual(release.validate_candidate(TAG, SHA, self.api), "")
        self.api.side_effect = [ref, dict(tag, tag="another")]
        with self.assertRaises(ValueError):
            release.validate_candidate(TAG, SHA, self.api)

    def test_branch_named_like_a_tag_is_rejected(self):
        self.api.side_effect = [{"ref": "refs/heads/" + TAG}]
        with self.assertRaises(ValueError):
            release.validate_candidate(TAG, SHA, self.api)
        self.create.assert_not_called()

    def test_bad_checks(self):
        self.green.return_value = False
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, ENV)
        self.create.assert_not_called()

    def test_duplicate(self):
        self.gh.return_value = '[[{"tag_name":"' + TAG + '"}]]'
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, ENV)
        self.create.assert_not_called()

    def test_corruption(self):
        self.assets.side_effect = ValueError("integrity")
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, dict(ENV, ALLOW_DRAFTS="true"))
        self.create.assert_not_called()

    def test_protected_branch(self):
        with self.assertRaises(ValueError):
            release.finish(TAG, SHA, "assets", True, self.api, dict(ENV, GITHUB_REF_PROTECTED="false"))
        self.create.assert_not_called()

    def test_prerelease_stays_a_draft(self):
        release.finish(TAG + "-rc.1", SHA, "assets", True, self.api, dict(ENV, ALLOW_DRAFTS="true"))
        command = self.create.call_args.args[0]
        self.assertTrue({"--verify-tag", "--draft", "--prerelease"} <= set(command))


class Inventory(unittest.TestCase):
    def test_missing_assets(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            release.check_assets(Path(tmp), TAG[1:])


if __name__ == "__main__":
    unittest.main()
