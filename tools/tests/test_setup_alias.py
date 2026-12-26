"""Restoring an existing checkout must never run the old Git alias."""
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tifore as t


class Repair(unittest.TestCase):
    def setUp(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        clean.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")
        self.enterContext(patch.dict(os.environ, clean, clear=True))
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve(strict=True)
        self.enterContext(patch.object(t, "ROOT", root))
        t.git("init", "--quiet")
        (root / ".gitflow").touch()
        self.old = "!" + shlex.quote((root / "old PC/python.exe").as_posix()) + " -B tools/tifore.py"
        self.key = "alias.tifore"
        t.git("config", "--local", self.key, self.old)

    def test_move_opt_in_preview_and_idempotence(self):
        self.assertEqual(t.main(["setup", "--yes"]), 1)
        self.assertEqual(t.main(["setup", "--repair", "--check"]), 3)
        self.assertEqual(t.main(["setup", "--repair", "--preview"]), 0)
        self.assertEqual(t.git("config", "--get", self.key).stdout.strip(), self.old)
        for _ in range(2):
            self.assertEqual(t.main(["setup", "--repair", "--yes"]), 0)
        self.assertEqual(t.main(["setup", "--repair", "--check"]), 0)
        self.assertEqual(t.git("config", "--get-all", self.key).stdout.splitlines(), [t.alias_value()])

    def test_live_and_custom_preserved(self):
        target = t.ROOT / "old PC/python.exe"
        target.parent.mkdir()
        target.touch()
        self.assertEqual(t.main(["setup", "--repair", "--yes"]), 1)
        target.unlink()
        for custom in (self.old + " && echo unexpected", "!python -B tools/tifore.py", "!bad '", "status"):
            t.git("config", "--local", self.key, custom)
            self.assertEqual(t.main(["setup", "--repair", "--yes"]), 1)
            self.assertEqual(t.git("config", "--get", self.key).stdout.strip(), custom)

    def test_global_and_duplicate_preserved(self):
        other = str(t.ROOT / "global")
        os.environ["GIT_CONFIG_GLOBAL"] = other
        t.git("config", "--global", self.key, self.old)
        self.assertEqual(t.main(["setup", "--repair", "--yes"]), 1)
        t.git("config", "--local", "--unset", self.key)
        self.assertEqual(t.main(["setup", "--repair", "--yes"]), 1)
        self.assertEqual(t.git("config", "--global", self.key).stdout.strip(), self.old)
        self.assertEqual(t.git("config", "--local", self.key, check=False).returncode, 1)

    def test_change_during_confirmation_preserved(self):
        def replace(_):
            t.git("config", "--local", self.key, "status")
            return True

        with patch.object(t, "confirm", side_effect=replace):
            self.assertEqual(t.main(["setup", "--repair"]), 1)
        self.assertEqual(t.git("config", "--get", self.key).stdout.strip(), "status")
