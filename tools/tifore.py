"""Optional, repository-local developer helper for Tifore."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata


REPOSITORY = "Tifore/tifore"
ROOT = Path(__file__).resolve().parents[1]
ISSUE_FIELDS = "number,title,state,labels,milestone,url,assignees"
# Read the shared branch conventions without requiring a Git extension.
TOPICS = ("bugfix", "ci", "build", "docs", "refactor", "perf", "test",
          "chore", "experiment", "feature")
TOPIC_PRIORITY = ("bugfix", "ci", "build", "refactor", "perf", "chore",
                  "experiment", "feature", "docs", "test")
LABEL_TYPES = {"bug": "bugfix", "ci": "ci", "build": "build",
               "documentation": "docs", "refactoring": "refactor",
               "performance": "perf", "testing": "test", "maintenance": "chore",
               "experimental": "experiment", "enhancement": "feature"}


class ToolError(Exception):
    pass


def run(*args, check=True, live=False):
    """Use argument lists (no shell interpolation of issue titles or user input)."""
    try:
        result = subprocess.run(args, cwd=ROOT, check=False,
                                capture_output=not live, text=True, encoding="utf-8",
                                errors="replace", stdin=None if live else subprocess.DEVNULL)
    except FileNotFoundError as error:
        raise ToolError(f"Command not found: {args[0]}") from error
    if check and result.returncode:
        # Never print authentication diagnostic output or token material.
        raise ToolError(f"{args[0]} {args[1]} failed (exit {result.returncode}).")
    return result


def git(*args, **kwargs):
    return run("git", *args, **kwargs)


def gh(*args):
    if os.environ.get("GH_HOST", "github.com").lower() != "github.com":
        raise ToolError("This helper only supports github.com.")
    return run("gh", *args).stdout


def confirm(message):
    if not sys.stdin.isatty():
        raise ToolError("Confirmation requires a terminal. Use --yes explicitly or --preview.")
    return input(f"{message} [y/N] ").strip().lower() in ("y", "yes")


def check_repository():
    top = Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
    if top != ROOT or not (ROOT / ".gitflow").is_file():
        raise ToolError("Run the helper from a Tifore checkout containing .gitflow.")


def report(label, action, required=True):
    try:
        text = action()
        print(f"[OK] {label}: {text}")
        return True
    except ToolError as error:
        print(f"[{'ERROR' if required else 'NOTE'}] {label}: {error}")
        return not required


def version_command(*args):
    lines = run(*args).stdout.splitlines()
    if not lines:
        raise ToolError(f"{args[0]} returned no version information.")
    return lines[0]


def doctor(_args):
    check_repository()
    print("[OK] Python:", sys.version.split()[0])
    git_ok = report("Git", lambda: version_command("git", "--version"))
    for name in ("cmake", "ctest", "clang-format", "gh"):
        tool = os.environ.get("TIFORE_CMAKE", "cmake") if name == "cmake" else name
        report(name, lambda: version_command(tool, "--version"), required=False)
    print("CMake and CTest are needed for native tests. GitHub CLI is optional for local work.")
    return 0 if git_ok else 1


def require_auth():
    if run("gh", "auth", "status", "--hostname", "github.com", check=False).returncode:
        raise ToolError("No valid GitHub CLI session. Run gh auth login in your terminal.")
    return "authenticated on github.com"


def alias_value():
    # Git shell aliases run at the repository root; the Python executable may contain spaces.
    python = Path(sys.executable).as_posix()
    return "!" + shlex.quote(python) + " -B tools/tifore.py"


def setup(args):
    check_repository()
    desired = alias_value()
    existing = git("config", "--get-all", "alias.tifore", check=False).stdout.splitlines()
    if existing and existing != [desired]:
        raise ToolError("An alias named tifore already exists. Review git config --show-origin --get-all alias.tifore yourself; it will not be overwritten.")
    if existing:
        print("Setup is already complete.")
        return 0
    print(f"Install local Git alias: {desired}")
    if args.preview:
        print("Preview only. No configuration changed.")
        return 0
    if not args.yes and not confirm("Apply these local configuration changes?"):
        print("Cancelled. No configuration changed.")
        return 0
    git("config", "--local", "alias.tifore", desired)
    print("Ready. Run: git tifore doctor")
    return 0


def get_issue(number):
    require_auth()
    return json.loads(gh("issue", "view", str(number), "--repo", REPOSITORY, "--json", ISSUE_FIELDS))


def issue_labels(issue):
    return {entry["name"] for entry in issue.get("labels", [])}


def print_issue(issue):
    # JSON quoting keeps terminal escape/control characters from issue metadata inert.
    print(f"#{issue['number']} {json.dumps(issue['title'], ensure_ascii=True)} [{issue['state']}]")
    print("  Labels: " + ", ".join(json.dumps(label) for label in sorted(issue_labels(issue))))
    milestone = issue.get("milestone") or {}
    print("  Milestone: " + json.dumps(milestone.get("title") or "none", ensure_ascii=True))
    print(f"  Issue: https://github.com/{REPOSITORY}/issues/{issue['number']}")


def issues(args):
    require_auth()
    result = json.loads(gh("issue", "list", "--repo", REPOSITORY, "--state", "open",
                           "--limit", str(args.limit), "--json", ISSUE_FIELDS))
    for issue in result:
        print_issue(issue)
    return 0


def issue(args):
    print_issue(get_issue(args.number))
    return 0


def slugify(title):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")
    return slug[:60].rstrip("-") or "work"


def branch_plan(issue, topic=None):
    if issue["state"] != "OPEN":
        raise ToolError("The issue is closed. Refusing to start new work.")
    labels = issue_labels(issue)
    if topic is None:
        topic = next((candidate for candidate in TOPIC_PRIORITY
                      if any(LABEL_TYPES.get(label) == candidate for label in labels)), "feature")
    name = f"{issue['number']}-{slugify(issue['title'])}"
    values = topic_config(topic)
    return topic, name, values["prefix"] + name, values["startPoint"]


def topic_config(topic):
    # Read the configured type's real parent, start point and prefix from shared Git Flow.
    if topic not in TOPICS:
        raise ToolError("Only regular development topics are supported.")
    prefix = f"gitflow.branch.{topic}."
    values = {key: git("config", "--file", str(ROOT / ".gitflow"), "--get", prefix + key).stdout.strip()
              for key in ("type", "parent", "startPoint", "prefix")}
    if values != {"type": "topic", "parent": "develop", "startPoint": "develop", "prefix": topic + "/"}:
        raise ToolError("Unexpected shared Git Flow topic configuration; inspect .gitflow before starting.")
    return values


def branch_exists(branch):
    return git("show-ref", "--verify", "--quiet", "refs/heads/" + branch, check=False).returncode == 0


def require_clean():
    if git("status", "--porcelain", "--untracked-files=normal").stdout.strip():
        raise ToolError("Working tree is not clean. Commit or save your changes first.")


def current_topic():
    branch = git("branch", "--show-current").stdout.strip()
    topic, separator, name = branch.partition("/")
    if not separator or not name or topic not in TOPICS:
        raise ToolError("Switch to a topic such as docs/improve-readme.")
    config = topic_config(topic)
    if branch != config["prefix"] + name:
        raise ToolError("Unexpected topic branch prefix.")
    return topic, name, branch, config["parent"]


def pr_issue_number(name, requested):
    match = re.match(r"^([1-9][0-9]*)-", name)
    inferred = int(match.group(1)) if match else None
    if requested and inferred and requested != inferred:
        raise ToolError("The requested issue differs from the issue number in the branch name.")
    return requested or inferred


def build_pr_body(number, summaries, tests):
    # Keep issue references informational.
    text = summaries + tests
    closing = re.compile(
        r"\b(?:clos(?:e|es|ed)|fix(?:es|ed)?|resolv(?:e|es|ed))(?:\s*:\s*|\s+)"
        r"(?:[\w.-]+/[\w.-]+)?#\d+|"
        r"\b(?:clos(?:e|es|ed)|fix(?:es|ed)?|resolv(?:e|es|ed))(?:\s*:\s*|\s+)https?://",
        re.IGNORECASE)
    if any(not entry.strip() or any(ord(char) < 32 or ord(char) == 127 for char in entry)
           for entry in text):
        raise ToolError("Summary and test entries must be nonempty single lines without control characters.")
    if any(closing.search(entry) for entry in text):
        raise ToolError("Use a neutral summary without issue-closing keywords.")
    body = ["## Summary", "", *["- " + entry.strip() for entry in summaries],
            "", "## Tests", "", *["- " + entry.strip() for entry in tests or ["Not run"]],
            ""]
    if number:
        body.extend([f"Refs #{number}", ""])
    return "\n".join(body)


def remote_head(branch):
    output = git("ls-remote", "--heads", "origin", "refs/heads/" + branch).stdout.strip()
    if not output:
        return None
    parts = output.split()
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{40,64}", parts[0]) or parts[1] != "refs/heads/" + branch:
        raise ToolError("Unexpected remote branch response.")
    return parts[0]


def is_ancestor(ancestor, descendant):
    result = git("merge-base", "--is-ancestor", ancestor, descendant, check=False)
    if result.returncode not in (0, 1):
        raise ToolError("Could not verify Git ancestry.")
    return result.returncode == 0


def require_no_other_topic_worktree(branch):
    data = git("worktree", "list", "--porcelain", "-z").stdout
    for block in data.split("\0\0"):
        lines = block.split("\0")
        if "branch refs/heads/" + branch in lines:
            paths = [line.removeprefix("worktree ") for line in lines if line.startswith("worktree ")]
            if len(paths) != 1 or Path(paths[0]).resolve() != ROOT:
                raise ToolError("Topic is checked out in another worktree. No automatic cleanup.")


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer.")
    return number


def actions(parser):
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--preview", action="store_true", help="Show the plan without changing anything")
    choice.add_argument("--yes", action="store_true", help="Explicitly approve the proposed changes")


def verify(args):
    flags = [flag for flag in ("--tools-only", "--full", "--format")
             if getattr(args, flag[2:].replace("-", "_"), False)]
    return run(sys.executable, "-B", "tools/verify.py", *flags, live=True, check=False).returncode


def build(args):
    check_repository()
    cmake = os.environ.get("TIFORE_CMAKE") or shutil.which("cmake")
    if not cmake:
        raise ToolError("CMake is required to build tiforec.")
    mode = "Release" if args.release else "Debug"
    out = ROOT / "build" / "local" / mode
    run(cmake, "-S", str(ROOT), "-B", str(out), "-DBUILD_TESTING=ON",
        "-DCMAKE_BUILD_TYPE=" + mode, live=True)
    run(cmake, "--build", str(out), "--config", mode, "--parallel", live=True)
    if args.command == "test":
        ctest = Path(cmake).with_name("ctest.exe" if os.name == "nt" else "ctest")
        run(str(ctest), "--test-dir", str(out), "-C", mode, "--output-on-failure",
            "--no-tests=error", live=True)
    return 0


def format_sources(args):
    check_repository()
    paths = git("ls-files", "-z", "--", "compiler").stdout.split("\0")
    files = [ROOT / f for f in paths if f.endswith((".cpp", ".hpp", ".h", ".cc"))]
    if not files or any(f.is_symlink() or not f.resolve().is_relative_to(ROOT / "compiler")
                        or not f.is_file() for f in files):
        raise ToolError("Check the tracked compiler source files.")
    flags = ["-i"] if args.apply else ["--dry-run", "--Werror"]
    return run("clang-format", *flags, *map(str, files), live=True, check=False).returncode


def parser():
    import tifore_workflow as workflow

    cli = argparse.ArgumentParser(
        prog="git tifore", description="Contribute to Tifore. Run without arguments for local status.",
        epilog="Typical flow: start, edit, stage your files, pr --check. Use git tifore help COMMAND.",
        allow_abbrev=False)
    commands = cli.add_subparsers(dest="command", metavar="COMMAND", title="Commands")
    cli.set_defaults(handler=workflow.status)

    def command(name, handler, label, **kwargs):
        p = commands.add_parser(name, help=label, description=label, allow_abbrev=False, **kwargs)
        p.set_defaults(handler=handler)
        return p

    command("status", workflow.status, "Show local status and the next step")
    p = command("issue", lambda a: issue(a) if a.number else issues(a), "List open issues or view one",
                aliases=["issues"])
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE")
    p.add_argument("--limit", type=positive_int, default=30)
    p = command("start", workflow.start, "Choose an issue and branch from the latest develop")
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE")
    p.add_argument("--type", choices=TOPICS)
    actions(p)
    for name, label in (("build", "Compile tiforec"), ("test", "Build and run CTest")):
        p = command(name, build, label)
        p.add_argument("--release", action="store_true", help="Use Release instead of Debug")
    p = command("format", format_sources, "Check tracked compiler sources with clang-format")
    p.add_argument("--apply", action="store_true", help="Rewrite the selected sources in place")
    p = command("check", verify, "Run all local tests and package checks offline")
    p.set_defaults(full=True)
    p.add_argument("--offline", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--format", action="store_true", help="Also check C++ formatting")
    p = command("pr", workflow.publish, "Open a PR to develop or update your existing PR")
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE", help="Optional issue reference")
    p.add_argument("-m", "--message", help="Commit the staged selection first")
    p.add_argument("--title", help="Title for a new PR")
    p.add_argument("--summary", action="append", help="Summary entry for a new PR")
    p.add_argument("--test", action="append", default=[], help="Test result for a new PR")
    p.add_argument("--check", action="store_true", help="Run full local checks before publishing")
    p.add_argument("--draft", action="store_true", help="Open as a draft")
    actions(p)
    actions(command("ready", workflow.ready, "Mark your draft ready for review"))
    actions(command("cleanup", workflow.cleanup, "Remove the current local topic after a verified merge"))
    actions(command("setup", setup, "Install this local Git alias"))
    command("doctor", doctor, "Check the local development tools")
    p = command("verify", verify, "Run a selection of local checks")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--tools-only", action="store_true", help="Skip native builds")
    choice.add_argument("--full", action="store_true", help="Also verify a release candidate")
    p.add_argument("--format", action="store_true", help="Require clang-format")
    return cli


def main(argv=None):
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11 or newer is required.")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "help":
        argv = [*argv[1:], "--help"]
    args = parser().parse_args(argv)
    try:
        return args.handler(args)
    except subprocess.TimeoutExpired:
        print("Error: request timed out. Check GitHub before retrying.", file=sys.stderr)
        return 1
    except (ToolError, ValueError, KeyError, TypeError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Interrupted. Inspect git status if an operation was already started.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # Expose a single module instance to the command handlers, including the same ToolError.
    sys.modules["tifore"] = sys.modules[__name__]
    sys.exit(main())
