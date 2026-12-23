"""Opt-in Linux checks. Each check builds and tests a new native tree."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from versions import source_version, verify_version

ROOT = Path(__file__).resolve().parents[1]


def required(name):
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"Cannot run the requested check. Missing {name}")
    return path


def settings(check):
    if check == "sanitize":
        return required("g++-15"), ["-DTIFORE_SANITIZE=ON"]
    if check != "tidy":
        raise ValueError("Unknown quality check")
    for suffix in ("-22", "-21", "-20", ""):
        tools = [shutil.which(tool + suffix) for tool in ("clang++", "clang-tidy", "clang-format")]
        if all(tools):
            cxx, tidy, formatter = tools
            sources = sorted(ROOT.glob("compiler/**/*.cpp")) + sorted(ROOT.glob("compiler/**/*.hpp"))
            subprocess.run([formatter, "--dry-run", "--Werror", *sources], cwd=ROOT, check=True)
            subprocess.run([tidy, "--verify-config"], cwd=ROOT, check=True)
            return cxx, ["-DTIFORE_CLANG_TIDY=ON", f"-DTIFORE_TIDY_EXE={tidy}"]
    raise SystemExit("Install matching clang++, clang-tidy and clang-format executables")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=["tidy", "sanitize"])
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Use a native Linux environment for these checks")
    suffix = verify_version(os.environ.get("REQUESTED") or source_version(ROOT), ROOT)
    cmake = Path(required(os.environ.get("TIFORE_CMAKE") or "cmake"))
    cxx, options = settings(args.check)
    required("ninja")
    subprocess.run([cxx, "--version"], check=True)
    with tempfile.TemporaryDirectory(prefix="tifore-quality-") as directory:
        subprocess.run([cmake, "-S", ROOT, "-B", directory, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Debug",
                        "-DBUILD_TESTING=ON", "-DTIFORE_WARNINGS_AS_ERRORS=ON", f"-DCMAKE_CXX_COMPILER={cxx}",
                        f"-DTIFORE_PRERELEASE={suffix}", *options], check=True)
        subprocess.run([cmake, "--build", directory, "--verbose"], check=True)
        subprocess.run([cmake.with_name("ctest"), "--test-dir", directory, "--output-on-failure",
                        "--no-tests=error"], check=True)


if __name__ == "__main__":
    main()
