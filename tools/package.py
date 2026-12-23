"""Install the current Release build in a temporary directory, package and smoke-test it."""

import argparse
import gzip
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from versions import parse_version

TARGETS = ("windows-x64", "linux-x64", "macos-x64", "macos-arm64")


def native_target():
    system = {"win32": "windows", "linux": "linux", "darwin": "macos"}[sys.platform]
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}[machine]
    return f"{system}-{arch}"


def package_name(version, target):
    parse_version(version)
    if target not in TARGETS:
        raise ValueError("Unsupported target")
    ext = "zip" if target.startswith("windows") else "tar.gz"
    return f"tiforec-{version}-{target}.{ext}"


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest() + "  " + path.name + "\n"


def binary_target(header):
    """Identify the four native targets from file magic and CPU. No code execution."""
    if header.startswith(b"MZ") and len(header) >= 64:
        offset = int.from_bytes(header[60:64], "little")
        if offset >= 64 and header[offset:offset + 6] == b"PE\0\0\x64\x86":
            return "windows-x64"
    if header.startswith(b"\x7fELF\x02\x01") and header[18:20] == b"\x3e\0":
        return "linux-x64"
    if header.startswith(b"\xcf\xfa\xed\xfe") and len(header) >= 32:
        cpu = int.from_bytes(header[4:8], "little")
        if cpu in (0x01000007, 0x0100000C):
            return "macos-x64" if cpu == 0x01000007 else "macos-arm64"
    raise ValueError("Unsupported or incomplete executable header")


def verify_member(name, stream, target, version):
    """Read bounded metadata and a prefix of the executable for verification."""
    if name == "version.txt":
        raw = stream.read(128)
        if raw not in (version.encode(), (version + "\n").encode(), (version + "\r\n").encode()):
            raise ValueError("Inconsistent version metadata")
    elif name == "LICENSE":
        license_file = Path(__file__).resolve().parents[1] / "LICENSE"
        expected = license_file.read_bytes().replace(b"\r\n", b"\n")
        raw = stream.read(2 * len(expected) + 1)
        if raw.replace(b"\r\n", b"\n") != expected:
            raise ValueError("License differs from this revision")
    else:
        raw = stream.read(65536)
        if binary_target(raw) != target:
            raise ValueError("Executable platform differs from the package name")
    return raw


def verify_archive(path, target, version, destination=None):
    if path.name != package_name(version, target) or path.is_symlink() or not path.is_file():
        raise ValueError("Unexpected package")
    checksum = path.with_name(path.name + ".sha256")
    if (checksum.is_symlink() or not checksum.is_file() or checksum.stat().st_size > 256
            or checksum.read_text(encoding="ascii") != digest(path)):
        raise ValueError("Checksum mismatch")
    if destination is not None:
        if target != native_target():
            raise ValueError("Only a native archive can be executed")
        destination.mkdir(exist_ok=False)
    windows = target.startswith("windows")
    exe = "bin/tiforec.exe" if windows else "bin/tiforec"
    names = {exe, "LICENSE", "version.txt"}
    # Read only exact file names. Never unpack arbitrary paths or links.
    with (zipfile.ZipFile(path) if windows else tarfile.open(path, "r:gz")) as archive:
        members = archive.namelist() if windows else archive.getnames()
        if len(members) != len(names) or set(members) != names:
            raise ValueError("Unexpected archive contents")
        for name in sorted(names):
            if windows:
                info = archive.getinfo(name)
                if (info.is_dir() or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                        or info.flag_bits & 1):
                    raise ValueError("Unsupported ZIP member")
                stream = archive.open(name)
            else:
                info = archive.getmember(name)
                if not info.isfile() or (name == exe and not info.mode & 0o111):
                    raise ValueError("Invalid archive member or executable mode")
                stream = archive.extractfile(info)
            with stream:
                size = info.file_size if windows else info.size
                if size > (256 * 1024 * 1024 if name == exe else 65536):
                    raise ValueError("Unexpected archive member size")
                prefix = verify_member(name, stream, target, version)
                if destination:
                    output = destination / name
                    output.parent.mkdir(exist_ok=True, parents=True)
                    with output.open("xb") as file:
                        file.write(prefix)
                        shutil.copyfileobj(stream, file)
                    if name == exe:
                        output.chmod(0o755)
                else:
                    # Read the complete stream to detect truncated data and ZIP CRC errors.
                    while stream.read(1024 * 1024):
                        pass
    if destination:
        if (destination / "version.txt").read_text().strip() != version:
            raise ValueError("Wrong installed metadata")
        installed = subprocess.run([destination / exe, "--version"], cwd=destination,
                                   text=True, capture_output=True, check=True, timeout=15)
        if installed.stdout != f"Tifore Compiler v{version}\n" or installed.stderr:
            raise ValueError("Unexpected installed compiler output")
        invalid = subprocess.run([destination / exe, "--unknown"], cwd=destination,
                                 text=True, capture_output=True, timeout=15)
        if invalid.returncode != 2 or invalid.stdout or not invalid.stderr.startswith("error[TFR0001]:"):
            raise ValueError("Unexpected installed compiler diagnostics")


def write_archive(stage, archive):
    """Same installed bytes and compressor yield the same archive, independent of file dates."""
    paths = sorted(stage.rglob("*"))
    if any(p.is_symlink() or not (p.is_dir() or p.is_file()) for p in paths):
        raise ValueError("Only regular files and directories may be staged")
    files = [(p, p.relative_to(stage).as_posix()) for p in paths if p.is_file()]
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive, "x") as z:
            for path, name in files:
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | (0o755 if name.startswith("bin/") else 0o644)) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with path.open("rb") as src, z.open(info, "w") as dst:
                    shutil.copyfileobj(src, dst)
    else:
        with archive.open("xb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
                for path, name in files:
                    info = tarfile.TarInfo(name)
                    info.mode = 0o755 if name.startswith("bin/") else 0o644
                    info.size = path.stat().st_size
                    with path.open("rb") as src:
                        tar.addfile(info, src)


def build_package(build, output, target, expected=None):
    if target != native_target():
        raise ValueError("Expected a native build on " + target)
    version = (build / "version.txt").read_text().strip()
    if expected is not None and version != expected:
        raise ValueError("Built version does not match the requested release")
    name = package_name(version, target)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        subprocess.run([os.environ.get("TIFORE_CMAKE") or "cmake", "--install", build,
                        "--config", "Release", "--prefix", stage], check=True)
        archive = Path(tmp) / name
        write_archive(stage, archive)
        repeat = Path(tmp) / "repeat" / name
        repeat.parent.mkdir()
        write_archive(stage, repeat)
        if digest(archive) != digest(repeat):
            raise ValueError("Packaging the same installation twice produced different bytes")
        checksum = Path(str(archive) + ".sha256")
        checksum.write_text(digest(archive), encoding="ascii", newline="\n")
        verify_archive(archive, target, version, Path(tmp) / "unpacked")
        for item in (archive, checksum):
            dest = output / item.name
            if dest.is_symlink() or (dest.exists() and not dest.is_file()):
                raise ValueError("Invalid output file")
            # Replace the directory entry rather than writing through a hard link.
            with tempfile.NamedTemporaryFile(dir=output, delete=False) as copy:
                temporary = Path(copy.name)
            try:
                shutil.copyfile(item, temporary)
                temporary.replace(dest)
            finally:
                temporary.unlink(missing_ok=True)
        verify_archive(output / name, target, version)
    print("Package smoke test passed:", name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=Path("build/Release"))
    parser.add_argument("--output", type=Path, default=Path("build/packages"))
    parser.add_argument("--target", choices=TARGETS, default=native_target())
    parser.add_argument("--version")
    args = parser.parse_args()
    build_package(args.build, args.output, args.target, args.version)
