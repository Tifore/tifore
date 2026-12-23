"""Offline release rehearsal. Header fixtures are data and are never executed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / ".github/scripts")]
import package
import quality
import release
import versions
from test_infrastructure import HEADERS, LICENSE


class PackageSet(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.folder = self.base / "assets"
        self.folder.mkdir()
        self.version = versions.source_version(ROOT) + "-rc.1"
        for target in package.TARGETS:
            stage = self.base / target
            (stage / "bin").mkdir(parents=True)
            exe = "bin/tiforec.exe" if target == "windows-x64" else "bin/tiforec"
            (stage / exe).write_bytes(HEADERS[target])
            (stage / "LICENSE").write_bytes(LICENSE)
            (stage / "version.txt").write_bytes(self.version.encode())
            path = self.package(target)
            package.write_archive(stage, path)
            self.checksum(path)

    def checksum(self, path):
        Path(str(path) + ".sha256").write_text(package.digest(path), encoding="ascii")

    def package(self, target):
        return self.folder / package.package_name(self.version, target)

    def test_all_targets_inspected_without_executing_them(self):
        with patch.object(package.subprocess, "run") as call:
            self.assertEqual(len(release.check_assets(self.folder, self.version)), 8)
            call.assert_not_called()

    def test_rehearsal_needs_no_token_or_tag(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GH_", "GITHUB_"))}
        env.update(REQUESTED=self.version)
        cmd = [sys.executable, "-B", ROOT / ".github/scripts/release.py", "--check-packages"]
        out = subprocess.run(cmd, env=env, cwd=self.base, capture_output=True, check=True, timeout=30)
        self.assertIn(b"Checked 8 files", out.stdout)
        fail = subprocess.run(cmd + ["--draft"], env=env, cwd=self.base, capture_output=True, timeout=30)
        self.assertEqual(fail.returncode, 2)

    def test_repacking_ignores_file_timestamps(self):
        for target in package.TARGETS:
            with self.subTest(target=target):
                stage = self.base / target
                os.utime(stage / "LICENSE", (1700000000, 1700000000))
                before = self.package(target)
                again = self.base / before.name
                package.write_archive(stage, again)
                self.assertEqual(before.read_bytes(), again.read_bytes())

    def test_unexpected_or_missing_asset(self):
        extra = self.folder / "extra"
        extra.write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            release.check_assets(self.folder, self.version)
        extra.unlink()
        self.package("macos-arm64").unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            release.check_assets(self.folder, self.version)

    def test_damaged_executable_with_recomputed_outer_digest(self):
        path = self.package("windows-x64")
        data = HEADERS["windows-x64"] + bytes(90000) + b"END OF EXECUTABLE"
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr("bin/tiforec.exe", data)
            archive.writestr("version.txt", self.version)
            archive.writestr("LICENSE", LICENSE)
        path.write_bytes(path.read_bytes().replace(b"END OF EXECUTABLE", b"END OF EXECUTABLX"))
        self.checksum(path)
        with self.assertRaises(zipfile.BadZipFile):
            release.check_assets(self.folder, self.version)

    def test_short_metadata_and_full_payload_must_agree(self):
        stage = self.base / "linux-x64"
        (stage / "version.txt").write_text("0.0.0")
        path = self.package("linux-x64")
        path.unlink()
        package.write_archive(stage, path)
        self.checksum(path)
        with self.assertRaisesRegex(ValueError, "metadata"):
            release.check_assets(self.folder, self.version)

    def test_reject_reused_destination(self):
        with patch.object(package, "native_target", return_value="windows-x64"), self.assertRaises(FileExistsError):
            package.verify_archive(self.package("windows-x64"), "windows-x64", self.version, self.base)

    def test_foreign_target_cannot_run(self):
        with patch.object(package, "native_target", return_value="linux-x64"), self.assertRaisesRegex(ValueError, "native"):
            package.verify_archive(self.package("macos-arm64"), "macos-arm64", self.version, self.base / "out")


class Policy(unittest.TestCase):
    def test_centuries_and_length(self):
        for date in ("20000229", "20240809", "20240229"):
            self.assertTrue(versions.parse_version("1.2.3-nightly." + date + ".1"))
        for suffix in ("nightly.19000229.1", "nightly.20260229.1", "nightly.20260431.2",
                       "nightly.20261200.1", "rc." + "1" * 76):
            with self.assertRaises(ValueError):
                versions.parse_version("1.2.3-" + suffix)

    def test_no_tidy_fallback_to_an_unchecked_build(self):
        with patch.object(quality.shutil, "which", return_value=None), self.assertRaises(SystemExit):
            quality.settings("tidy")

    def test_matching_clang_tools(self):
        with patch.object(quality.shutil, "which", side_effect=lambda n: n if n.endswith("-21") else None), \
                patch.object(quality.subprocess, "run") as run:
            cxx, settings = quality.settings("tidy")
            self.assertEqual(cxx, "clang++-21")
            self.assertIn("-DTIFORE_TIDY_EXE=clang-tidy-21", settings)
            self.assertEqual(run.call_count, 2)

    def test_sanitizer_selection(self):
        with patch.object(quality.shutil, "which", return_value="g++-15"):
            self.assertEqual(quality.settings("sanitize"), ("g++-15", ["-DTIFORE_SANITIZE=ON"]))


if __name__ == "__main__":
    unittest.main()
