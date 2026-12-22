"""Optional, repository-local developer helper for Tifore."""

import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unicodedata

REPOSITORY = "Tifore/tifore"
ROOT = Path(__file__).resolve().parents[1]
MIN_FLOW = (2, 1, 0)
ISSUE_FIELDS = "number,title,state,labels,milestone,url,assignees"
# Regular topic branches only. Releases, hotfixes and support need their own flow.
TOPICS = ("bugfix", "ci", "build", "docs", "refactor", "perf", "test",
          "chore", "experiment", "feature")
LABEL_TYPES = {"bug": "bugfix", "ci": "ci", "build": "build",
               "documentation": "docs", "refactoring": "refactor",
               "performance": "perf", "testing": "test", "maintenance": "chore",
               "experimental": "experiment", "enhancement": "feature"}
CANONICAL = {"https://github.com/tifore/tifore", "git@github.com:tifore/tifore",
             "ssh://git@github.com/tifore/tifore"}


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
        raise ToolError(f"{args[0]} {args[1]} failed (exit {result.returncode})")
    return result


def git(*args, **kwargs):
    return run("git", *args, **kwargs)


def gh(*args):
    return run("gh", *args).stdout


def confirm(message):
    if not sys.stdin.isatty():
        raise ToolError("Confirmation requires a terminal. Use --yes explicitly or --preview.")
    return input(f"{message} [y/N] ").strip().lower() in ("y", "yes")


def check_repository():
    top = Path(git("rev-parse", "--show-toplevel").stdout.strip()).resolve()
    if top != ROOT or not (ROOT / ".gitflow").is_file():
        raise ToolError("Run the helper from a Tifore checkout containing .gitflow.")


def check_origin():
    url = git("config", "--local", "--get", "remote.origin.url").stdout.strip().lower()
    if url.removesuffix(".git").rstrip("/") not in CANONICAL:
        raise ToolError("Guided branch creation requires origin = Tifore/tifore. Use normal Git Flow for forks for now.")


def flow_version():
    output = git("flow", "version").stdout.strip()
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\s+\(git-flow-next\)", output)
    if not match or tuple(map(int, match.groups())) < MIN_FLOW:
        raise ToolError("Git Flow Next >= 2.1.0 is required (not the legacy git-flow). Check PATH.")
    return output


def flow_status():
    initialized = git("config", "--local", "--bool", "--get", "gitflow.initialized", check=False)
    if initialized.returncode or initialized.stdout.strip() != "true":
        return False
    return git("flow", "config", "status", check=False).returncode == 0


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
    results = [report("Python", lambda: sys.version.split()[0]),
               report("Git", lambda: version_command("git", "--version")),
               report("Git Flow Next", flow_version),
               report("GitHub CLI", lambda: version_command("gh", "--version"))]
    if results[2]:
        results.append(report("Shared Git Flow config", require_flow_sync))
    if results[3]:
        results.append(report("GitHub authentication", require_auth))
    report("CMake (optional PATH check; CLion may use a bundled copy)",
           lambda: version_command("cmake", "--version"), required=False)
    report("Ninja (optional PATH check; CLion may use a bundled copy)",
           lambda: version_command("ninja", "--version"), required=False)
    return 0 if all(results) else 1


def require_flow_sync():
    if not flow_status():
        raise ToolError("Shared .gitflow not active or out of sync. Run setup to review synchronization.")
    return "in sync"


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
    flow_version()
    desired = alias_value()
    existing = git("config", "--get-all", "alias.tifore", check=False).stdout.splitlines()
    if existing and existing != [desired]:
        raise ToolError("An alias named tifore already exists. Review git config --show-origin --get-all alias.tifore yourself; it will not be overwritten.")
    sync = not flow_status()
    if sync:
        print("Shared Git Flow configuration must be synchronized into this clone's local Git config.")
    if not existing:
        print(f"Install local Git alias: {desired}")
    if not sync and existing:
        print("Setup is already complete.")
        return 0
    if args.preview:
        print("Preview only. No configuration changed.")
        return 0
    if not args.yes and not confirm("Apply these local configuration changes?"):
        print("Cancelled. No configuration changed.")
        return 0
    if sync:
        # Do not opt in to hooks or change Git Flow's global settings.
        git("flow", "config", "sync", live=True)
        require_flow_sync()
    if not existing:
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
        topic = next((candidate for candidate in TOPICS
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


def start(args):
    check_repository()
    check_origin()
    flow_version()
    require_flow_sync()
    selected = get_issue(args.number)
    print_issue(selected)
    topic, name, branch, base = branch_plan(selected, args.type)
    print(f"Plan: {branch} from origin/{base}, target PR: {base}")
    require_clean()
    if branch_exists(branch):
        raise ToolError(f"Branch {branch} already exists. Switch to it manually.")
    if args.preview:
        print("Preview only. No branch or GitHub data changed.")
        return 0
    if not args.yes and not confirm("Fetch the base and create this local topic branch?"):
        print("Cancelled. No branch changed.")
        return 0
    # Never accidentally reuse a published topic branch with the same issue/name.
    published = git("ls-remote", "--heads", "origin", f"refs/heads/{branch}").stdout.strip()
    if published:
        raise ToolError(f"Branch {branch} already exists on origin. No branch created.")
    git("fetch", "origin", f"+refs/heads/{base}:refs/remotes/origin/{base}", live=True)
    remote_ref = f"refs/remotes/origin/{base}"
    if branch_exists(base):
        # Refuse local commits/divergence instead of merging or resetting them.
        if git("merge-base", "--is-ancestor", f"refs/heads/{base}", remote_ref, check=False).returncode:
            raise ToolError(f"Local {base} is ahead of or diverged from origin/{base}. No branch created.")
        git("switch", base, live=True)
        git("merge", "--ff-only", remote_ref, live=True)
    else:
        git("switch", "--create", base, "--track", f"origin/{base}", live=True)
    require_clean()
    if git("rev-parse", "HEAD").stdout != git("rev-parse", remote_ref).stdout:
        raise ToolError("Base is not identical to the fetched origin branch. No topic branch created.")
    git("flow", topic, "start", name, "--no-fetch", "--no-worktree", live=True)
    if git("branch", "--show-current").stdout.strip() != branch:
        raise ToolError("Git Flow did not switch to the expected branch; inspect git status.")
    print(f"Ready on {branch}. GitHub issue #{args.number} has not been modified.")
    return 0


def require_publish_origin():
    # git-flow can use a configured remote; Git can also have a separate push URL.
    configured = git("config", "--get", "gitflow.origin", check=False)
    if configured.returncode not in (0, 1) or configured.stdout.strip() not in ("", "origin"):
        raise ToolError("The Git Flow remote must be origin.")
    for options in (("--all",), ("--push", "--all")):
        urls = git("remote", "get-url", *options, "origin").stdout.splitlines()
        if len(urls) != 1 or urls[0].lower().removesuffix(".git").rstrip("/") not in CANONICAL:
            raise ToolError("The effective fetch and push URLs must both be Tifore/tifore.")


def current_topic():
    branch = git("branch", "--show-current").stdout.strip()
    topic, separator, name = branch.partition("/")
    if not separator or not name or topic not in TOPICS:
        raise ToolError("Switch to a regular Git Flow topic branch (not main, develop, release or hotfix).")
    config = topic_config(topic)
    if branch != config["prefix"] + name:
        raise ToolError("Unexpected topic branch prefix.")
    return topic, name, branch, config["parent"]


def pr_issue_number(name, requested):
    match = re.match(r"^([1-9][0-9]*)-", name)
    inferred = int(match.group(1)) if match else None
    if requested and inferred and requested != inferred:
        raise ToolError("The requested issue differs from the issue number in the branch name.")
    if not requested and not inferred:
        raise ToolError("This branch has no issue number. Pass the issue number explicitly.")
    return requested or inferred


def build_pr_body(number, summaries, tests, closes):
    # Explicit closure intent is generated only by --closes, never inferred.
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
        raise ToolError("Use --closes to request closing the selected issue; do not put closing keywords in text.")
    body = ["## Summary", "", *["- " + entry.strip() for entry in summaries],
            "", "## Tests", "", *["- " + entry.strip() for entry in tests or ["Not run"]],
            "", f"{'Closes' if closes else 'Refs'} #{number}", ""]
    return "\n".join(body)


def open_prs(branch):
    data = json.loads(gh("pr", "list", "--repo", REPOSITORY, "--head", branch,
                         "--state", "open", "--limit", "100",
                         "--json", "number,url,headRefName,baseRefName,isCrossRepository"))
    return [pr for pr in data if pr["headRefName"] == branch and not pr["isCrossRepository"]]


def remote_head(branch):
    output = git("ls-remote", "--heads", "origin", "refs/heads/" + branch).stdout.strip()
    if not output:
        return None
    parts = output.split()
    if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{40,64}", parts[0]) or parts[1] != "refs/heads/" + branch:
        raise ToolError("Unexpected remote branch response.")
    return parts[0]


def default_branch():
    data = json.loads(gh("repo", "view", REPOSITORY, "--json", "defaultBranchRef"))
    return data["defaultBranchRef"]["name"]


def create_pr(args):
    check_repository()
    check_origin()
    require_publish_origin()
    flow_version()
    require_flow_sync()
    _, _, branch, base = current_topic()
    number = pr_issue_number(branch.partition("/")[2], args.number)
    selected = get_issue(number)
    if selected["state"] != "OPEN":
        raise ToolError("The selected issue is closed.")
    if not args.title.strip() or any(ord(char) < 32 or ord(char) == 127 for char in args.title):
        raise ToolError("PR title must be a nonempty single line without control characters.")
    if args.closes and args.draft:
        raise ToolError("Create drafts with Refs; request closure only when work is complete.")
    if args.closes and default_branch() != base:
        raise ToolError("Closing keywords only work when the PR targets the default branch. Use Refs for now.")
    body = build_pr_body(number, args.summary, args.test, args.closes)
    milestone = (selected.get("milestone") or {}).get("title")
    print_issue(selected)
    print(f"PR: {branch} -> {base}{' (draft)' if args.draft else ''}")
    print("Title:", args.title)
    print("Milestone:", json.dumps(milestone, ensure_ascii=True))
    print(body)
    existing = open_prs(branch)
    if existing:
        if len(existing) != 1 or existing[0]["baseRefName"] != base:
            raise ToolError("An open PR already exists with an unexpected destination. Review it on GitHub.")
        print("Existing PR:", json.dumps(existing[0]["url"]))
        print("No changes made; use GitHub to edit the existing PR.")
        return 0
    head = git("rev-parse", "HEAD").stdout.strip()
    published = remote_head(branch)
    if published is not None and published != head:
        raise ToolError("The remote topic differs from HEAD. Reconcile or push normally before creating a PR.")
    if args.preview:
        print("Preview only: " + ("branch already published." if published else "would publish using git flow publish."))
        print("No Git or GitHub changes made.")
        return 0
    require_clean()
    if not args.yes and not confirm("Publish this topic if needed and create the PR on GitHub?"):
        print("Cancelled. No changes made.")
        return 0
    # Revalidate after confirmation; a concurrent branch edit or PR must not be overwritten.
    if current_topic()[2:] != (branch, base) or git("rev-parse", "HEAD").stdout.strip() != head:
        raise ToolError("The topic changed during confirmation. Run the command again.")
    require_clean()
    require_publish_origin()
    if open_prs(branch):
        raise ToolError("A PR was created in the meantime; inspect it on GitHub.")
    current_issue = get_issue(number)
    if current_issue["state"] != "OPEN" or (current_issue.get("milestone") or {}).get("title") != milestone:
        raise ToolError("The issue or milestone changed. Review the plan again.")
    if args.closes and default_branch() != base:
        raise ToolError("The default branch changed; closure would not work.")
    git("fetch", "origin", f"+refs/heads/{base}:refs/remotes/origin/{base}", live=True)
    base_ref = f"refs/remotes/origin/{base}"
    count = git("rev-list", "--count", f"{base_ref}..HEAD").stdout.strip()
    if not count.isdigit():
        raise ToolError("Could not check the number of unmerged commits.")
    if int(count) == 0:
        raise ToolError("No topic commits to propose. Nothing published.")
    if current_topic()[2:] != (branch, base) or git("rev-parse", "HEAD").stdout.strip() != head:
        raise ToolError("The topic changed before publication.")
    require_clean()
    published = remote_head(branch)
    if published is None:
        git("flow", "publish", "--no-push-option", live=True)
    elif published != head:
        raise ToolError("The remote topic changed during confirmation; nothing overwritten.")
    if remote_head(branch) != head:
        raise ToolError("Remote branch was not verified at HEAD. Inspect the published branch before retrying.")
    # --head avoids gh's automatic push/fork path; pass all content explicitly.
    command = ["pr", "create", "--repo", REPOSITORY, "--base", base, "--head", branch,
               "--title=" + args.title, "--body=" + body]
    if milestone:
        command.append("--milestone=" + milestone)
    if args.draft:
        command.append("--draft")
    try:
        url = gh(*command).strip()
    except ToolError as error:
        raise ToolError("PR creation failed after publication. Check GitHub; rerun safely if no PR exists.") from error
    print("Created PR:", json.dumps(url))
    print("Review the linked issue and CI on GitHub before merging.")
    return 0


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer.")
    return number


def actions(parser):
    parser.add_argument("--preview", action="store_true", help="Show the plan without changing anything")
    parser.add_argument("--yes", action="store_true", help="Explicitly approve the proposed changes")


def main(argv=None):
    if sys.version_info < (3, 11):
        raise SystemExit("Python 3.11 or newer is required.")
    parser = argparse.ArgumentParser(prog="git tifore", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Check required development tools").set_defaults(handler=doctor)
    p = commands.add_parser("setup", help="Install the local alias and review Git Flow sync")
    actions(p); p.set_defaults(handler=setup)
    p = commands.add_parser("issues", help="List open issues"); p.add_argument("--limit", type=positive_int, default=30); p.set_defaults(handler=issues)
    p = commands.add_parser("issue", help="Inspect one issue"); p.add_argument("number", type=positive_int); p.set_defaults(handler=issue)
    p = commands.add_parser("start", help="Create a local Git Flow topic from an issue")
    p.add_argument("number", type=positive_int); p.add_argument("--type", choices=TOPICS)
    actions(p); p.set_defaults(handler=start)
    p = commands.add_parser("pr", help="Publish a regular topic and create a pull request")
    p.add_argument("number", nargs="?", type=positive_int, help="Issue number; inferred from numbered branches")
    p.add_argument("--title", required=True)
    p.add_argument("--summary", action="append", required=True, help="Repeat for each actual change")
    p.add_argument("--test", action="append", default=[], help="Repeat for each actual test; defaults to Not run")
    p.add_argument("--draft", action="store_true")
    p.add_argument("--closes", action="store_true", help="Explicitly request issue closure on merge to the default branch")
    actions(p); p.set_defaults(handler=create_pr)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ToolError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Interrupted. Inspect git status if an operation was already started.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
