"""Run isolated local builds and tests. GitHub inventory is optional and read-only."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = (sys.executable, "-B")


def run(*command, env=None):
    print("+", *command, flush=True)
    try:
        subprocess.run(command, cwd=ROOT, check=True, env=env)
    except FileNotFoundError:
        raise SystemExit(f"Missing tool: {command[0]}. Run git tifore doctor.") from None
    except subprocess.CalledProcessError as error:
        print(f"Check failed (exit {error.returncode}). See the output above.", file=sys.stderr)
        raise SystemExit(error.returncode) from None


def tests():
    print("Running offline tests with simulated GitHub responses.", flush=True)
    for suite in ("tools/tests", ".github/scripts"):
        run(*PYTHON, "-m", "unittest", "discover", "-b", "-s", suite, "-p", "test_*.py")
    if os.name == "nt":
        run(shutil.which("pwsh") or "powershell", "-NoProfile", "-File", "tools/tests/test_setup.ps1")
    else:
        run("bash", "-n", "setup.sh")
        run("bash", "tools/tests/test_setup.sh")


def must_reject(command, marker, label=None):
    attempt = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=120)
    output = attempt.stdout + attempt.stderr
    warning = marker == b"TIFORE_UNUSED_PROBE"
    wrong_diagnostic = warning and b"C4101" not in output and b"unused-variable" not in output
    if attempt.returncode == 0 or marker not in output or wrong_diagnostic:
        print(output.decode(errors="replace")[-2000:])
        raise RuntimeError("The negative test did not fail for the expected reason")
    print("Correctly rejected:", label or marker.decode())


def builds(out, prerelease):
    cmake = os.environ.get("TIFORE_CMAKE") or shutil.which("cmake")
    if not cmake:
        raise SystemExit("Install CMake 4.5.2 or newer.")
    ctest = Path(cmake).with_name("ctest.exe" if os.name == "nt" else "ctest")
    for mode in ("Debug", "Release"):
        build = out / mode
        args = ["-S", ROOT, "-B", build, "-DBUILD_TESTING=ON", "-DTIFORE_WARNINGS_AS_ERRORS=ON",
                "-DTIFORE_TEST_WARNINGS=ON",
                f"-DTIFORE_PRERELEASE={prerelease}"]
        if os.name == "nt":
            args.append("-DCMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded")
        # Fresh single-config build trees read the environment at initialization.
        # Multi-config generators select the mode at build/test time.
        run(cmake, *args, env=dict(os.environ, CMAKE_BUILD_TYPE=mode))
        cache = (build / "CMakeCache.txt").read_text(encoding="utf-8", errors="replace")
        if "CMAKE_CONFIGURATION_TYPES:" not in cache and f"CMAKE_BUILD_TYPE:STRING={mode}\n" not in cache:
            raise RuntimeError(f"Unexpected CMake configuration, expected {mode}")
        run(cmake, "--build", build, "--config", mode, "--parallel")
        run(ctest, "--test-dir", build, "-C", mode, "--output-on-failure", "--no-tests=error")
    check_rejections(cmake, build)
    from versions import source_version
    expected = source_version(ROOT) + ("-" + prerelease if prerelease else "")
    run(*PYTHON, "tools/package.py", "--build", out / "Release", "--output", out / "packages",
        "--version", expected)


def check_rejections(cmake, build):
    exe = (build / "tiforec-path-Release.txt").read_text(encoding="utf-8").strip()
    must_reject([cmake, "-DTIFOREC=" + exe, "-DEXPECTED_VERSION=deliberately-wrong",
                 "-P", "tests/compiler-smoke.cmake"], b"Unexpected output")
    must_reject([cmake, "--build", build, "--config", "Release", "--target", "warning_probe"],
                b"TIFORE_UNUSED_PROBE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools-only", action="store_true", help="Skip CMake, CTest and packaging")
    parser.add_argument("--prerelease", default="", help="Optional suffix, e.g. rc.1")
    parser.add_argument("--format", action="store_true", help="Require clang-format and check C++ sources")
    parser.add_argument("--full", action="store_true", help="Also test an isolated rc.1 build and all CLI channels")
    args = parser.parse_args()
    if args.tools_only and (args.full or args.prerelease):
        parser.error("--tools-only cannot validate native builds")
    if args.full and args.prerelease:
        parser.error("Choose --full or an individual --prerelease")
    if args.prerelease:
        from versions import parse_version, source_version
        try:
            parse_version(source_version(ROOT) + "-" + args.prerelease)
        except ValueError as error:
            parser.error(str(error))
    tests()
    if args.format:
        run("clang-format", "--dry-run", "--Werror", *sorted(ROOT.glob("compiler/**/*.cpp")))
    if args.full:
        run(*PYTHON, "tools/tests/check_onboarding.py")
        from versions import parse_version, source_version
        for suffix in ("alpha.1", "beta.1", "rc.1", "nightly.20261223.1"):
            parse_version(source_version(ROOT) + "-" + suffix)
        for suffix in ("rc.0", "nightly.20260229.1", "alpha.01"):
            must_reject([*PYTHON, "tools/verify.py", "--prerelease", suffix], b"verify.py: error:", suffix)
        print("Version channel checks passed.")
    if not args.tools_only:
        (ROOT / "build").mkdir(exist_ok=True)
        for suffix in (("", "rc.1") if args.full else (args.prerelease,)):
            print("Testing:", suffix or "base version", flush=True)
            with tempfile.TemporaryDirectory(prefix="verify-", dir=ROOT / "build") as directory:
                builds(Path(directory), suffix)
    print("Selected local checks passed. No GitHub writes.", flush=True)
