"""Offline checks for versions and native packages."""

import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import package
import versions


class Versions(unittest.TestCase):
    def test_channels(self):
        for suffix in ("", "alpha.1", "beta.11", "rc.3", "nightly.20261222.5"):
            text = "1.20.3" + ("-" + suffix if suffix else "")
            self.assertEqual(versions.parse_version(text), ("1.20.3", suffix))

    def test_invalid_versions(self):
        for text in ("v1.0.0", "1.0", "03.4.1", "1.2.3-rc.0", "1.0.0-stable",
                     "1.0.0-nightly.20260229.1", "1.2.3\n", "a;echo", "1.2.3-alpha.01"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                versions.parse_version(text)

    def test_source_disagreement(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "CMakeLists.txt").write_text("project(Tifore VERSION 3.2.1 LANGUAGES CXX)\n")
            self.assertEqual(versions.verify_version("3.2.1-beta.1", tmp), "beta.1")
            with self.assertRaises(ValueError):
                versions.verify_version("3.2.0", tmp)


LICENSE = (Path(__file__).resolve().parents[2] / "LICENSE").read_bytes()
# Minimal header fixtures for target checks only. They are never executed.
HEADERS = {
    "windows-x64": b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0\x64\x86",
    "linux-x64": b"\x7fELF\x02\x01" + bytes(12) + b"\x3e\0",
    "macos-x64": b"\xcf\xfa\xed\xfe\x07\0\0\x01" + bytes(24),
    "macos-arm64": b"\xcf\xfa\xed\xfe\x0c\0\0\x01" + bytes(24),
}


class Packages(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.version = "1.2.3"
        self.zip = self.folder / package.package_name(self.version, "windows-x64")
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("bin/tiforec.exe", HEADERS["windows-x64"])
            archive.writestr("version.txt", self.version)
            archive.writestr("LICENSE", LICENSE)
        self.write_checksum(self.zip)

    def write_checksum(self, path):
        Path(str(path) + ".sha256").write_text(package.digest(path), encoding="ascii")

    def test_checksum_detects_damage(self):
        package.verify_archive(self.zip, "windows-x64", self.version)
        self.zip.write_bytes(b"damage")
        with self.assertRaisesRegex(ValueError, "Checksum"):
            package.verify_archive(self.zip, "windows-x64", self.version)

    def test_extra_member_rejected(self):
        with zipfile.ZipFile(self.zip, "a") as archive:
            archive.writestr("../outside", b"unexpected")
        self.write_checksum(self.zip)
        with self.assertRaisesRegex(ValueError, "contents"):
            package.verify_archive(self.zip, "windows-x64", self.version)

    def test_executable_bit_required(self):
        for mode in (0o755, 0o644):
            path = self.folder / package.package_name(self.version, "linux-x64")
            with tarfile.open(path, "w:gz") as archive:
                for name in ("bin/tiforec", "LICENSE", "version.txt"):
                    info = tarfile.TarInfo(name)
                    data = {"bin/tiforec": HEADERS["linux-x64"], "LICENSE": LICENSE,
                            "version.txt": self.version.encode()}[name]
                    info.mode, info.size = mode, len(data)
                    archive.addfile(info, io.BytesIO(data))
            self.write_checksum(path)
            if mode == 0o755:
                package.verify_archive(path, "linux-x64", self.version)
            else:
                with self.assertRaises(ValueError):
                    package.verify_archive(path, "linux-x64", self.version)

    def test_reject_platform_mismatch_with_valid_checksum(self):
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("bin/tiforec.exe", HEADERS["macos-arm64"])
            archive.writestr("LICENSE", LICENSE)
            archive.writestr("version.txt", self.version)
        self.write_checksum(self.zip)
        with self.assertRaisesRegex(ValueError, "platform"):
            package.verify_archive(self.zip, "windows-x64", self.version)

    def test_each_header_and_target(self):
        for target, data in HEADERS.items():
            self.assertEqual(package.binary_target(data), target)
            for other in set(package.TARGETS) - {target}:
                with self.assertRaises(ValueError):
                    package.verify_member("bin/tiforec", io.BytesIO(data), other, self.version)

    def test_invalid_headers(self):
        for header in (b"", b"MZ", b"\x7fELF", b"MZ" + bytes(127), b"\xcf\xfa\xed\xfe" + bytes(32)):
            with self.assertRaises(ValueError):
                package.binary_target(header)

    def test_wrong_licence_or_version(self):
        for name, value in (("LICENSE", b"wrong"), ("version.txt", b"1.2.3" + bytes(200))):
            with self.assertRaises(ValueError):
                package.verify_member(name, io.BytesIO(value), "windows-x64", self.version)

    def test_invalid_platform(self):
        with self.assertRaises(ValueError):
            package.package_name(self.version, "freebsd-x64")


if __name__ == "__main__":
    unittest.main()
