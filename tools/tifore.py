"""Optional, repository-local developer helper for Tifore."""

import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unicodedata

from versions import parse_version

REPOSITORY = "Tifore/tifore"
ROOT = Path(__file__).resolve().parents[1]
MIN_FLOW = (2, 1, 0)
ISSUE_FIELDS = "number,title,state,labels,milestone,url,assignees"
# Regular topic branches only. Releases, hotfixes and support need their own flow.
TOPICS = ("bugfix", "ci", "build", "docs", "refactor", "perf", "test",
          "chore", "experiment", "feature")
TOPIC_PRIORITY = ("bugfix", "ci", "build", "refactor", "perf", "chore",
                  "experiment", "feature", "docs", "test")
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
        hint = ""
        if args[:2] == ("gh", "api") and "graphql" in args:
            hint = " Check gh auth status and Project access. Use --no-track to skip card updates."
        elif args[:2] == ("gh", "project"):
            hint = " Check Project write access, then rerun git tifore sync."
        raise ToolError(f"{args[0]} {args[1]} failed (exit {result.returncode}).{hint}")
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
    if getattr(args, "track", False):
        print("After creation, request Project status updates for the PR and issue.")
        project_snapshot()  # Read-only permission/configuration preflight.
    existing = open_prs(branch)
    if existing:
        if len(existing) != 1 or existing[0]["baseRefName"] != base:
            raise ToolError("An open PR already exists with an unexpected destination. Review it on GitHub.")
        print("Existing PR:", json.dumps(existing[0]["url"]))
        print("No changes made; use GitHub to edit the existing PR.")
        return 0
    head = git("rev-parse", "HEAD").stdout.strip()
    if getattr(args, "original", (branch, head)) != (branch, head):
        raise ToolError("Topic changed after preparing the PR. Review the current commits.")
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
    print("Review the referenced issue and CI on GitHub before merging.")
    if getattr(args, "track", False) or getattr(args, "guided", False):
        match = re.fullmatch(r"https://github\.com/Tifore/tifore/pull/([1-9][0-9]*)", url, re.IGNORECASE)
        if not match:
            raise ToolError("PR created; unexpected URL. Use track-pr with its number manually.")
        if getattr(args, "guided", False):
            from tifore_workflow import follow_up
            return follow_up(int(match[1]), branch, number, head, tracking=args.track,
                             expected_draft=args.draft, expected_closes=args.closes)
        try:
            track_pr(argparse.Namespace(number=int(match[1]), issue=number, complete=False, preview=False, yes=True))
        except (ToolError, ValueError, KeyError) as error:
            raise ToolError(f"PR created; Project update incomplete: {error}. Retry track-pr after auto-add.") from error
    return 0


PROJECT_OWNER = "Tifore"
PROJECT_NUMBER = "1"
PROJECT_TITLE = "Tifore Development"
EXPECTED_CI = {
    "Windows x64 (MSVC) / Debug", "Windows x64 (MSVC) / Release",
    "Linux x64 (GCC) / Debug", "Linux x64 (GCC) / Release",
    "macOS x64 (Apple Clang) / Debug + Release",
}


def get_pull_request(number):
    require_auth()
    fields = ("number,url,state,isDraft,isCrossRepository,baseRefName,headRefName,"
              "headRefOid,mergeCommit,reviewDecision,body")
    pr = json.loads(gh("pr", "view", str(number), "--repo", REPOSITORY, "--json", fields))
    if pr["number"] != number or pr["isCrossRepository"] or pr["url"].lower() != pr_url(number).lower():
        raise ToolError("Only same-repository pull requests are supported by this command.")
    return pr


def pr_url(number):
    return f"https://github.com/{REPOSITORY}/pull/{number}"


def issue_url(number):
    return f"https://github.com/{REPOSITORY}/issues/{number}"


def pr_topic(pr):
    branch = pr["headRefName"]
    topic, separator, name = branch.partition("/")
    if not separator or not name or topic not in TOPICS:
        raise ToolError("Only regular development topic PRs are supported.")
    config = topic_config(topic)
    if branch != config["prefix"] + name or pr["baseRefName"] != config["parent"]:
        raise ToolError("PR does not target the configured topic parent.")
    return topic, name, branch, config["parent"]


def require_passing_checks(number):
    checks = json.loads(gh("pr", "checks", str(number), "--repo", REPOSITORY,
                           "--json", "name,workflow,bucket"))
    passed = {c["name"] for c in checks if c["workflow"] == "CI" and c["bucket"] == "pass"}
    # A missing, skipped, pending, cancelled or failed required CI job never counts as success.
    if not EXPECTED_CI <= passed or any(c["bucket"] not in ("pass", "skipping") for c in checks):
        raise ToolError("Expected CI checks have not all succeeded. No completion update.")


def require_merged_push(pr):
    # A passing PR check does not prove that the merge commit passed.
    from github_admin import get, green_push
    try:
        if not green_push(get, pr["baseRefName"], (pr.get("mergeCommit") or {}).get("oid")):
            raise ToolError("Wait for a complete green CI push on the merge commit before completing the issue.")
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        raise ToolError("Cannot verify the push after merge. The issue stays unchanged.") from error


def project_snapshot():
    # Match the entire active/archived Project by identity, not a capped list.
    # This is read-only and uses the user's authenticated gh session.
    query = """
    query($endCursor: String) {
      organization(login: "Tifore") {
        projectV2(number: 1) {
          id title number closed
          items(first: 100, after: $endCursor, archivedStates: [ARCHIVED, NOT_ARCHIVED]) {
            nodes {
              id isArchived
              content { ... on Issue { url } ... on PullRequest { url } }
              status: fieldValueByName(name: "Status") {
                ... on ProjectV2ItemFieldSingleSelectValue { name }
              }
            }
            pageInfo { hasNextPage endCursor }
          }
        }
      }
    }
    """
    pages = json.loads(gh("api", "graphql", "--paginate", "--slurp", "-f", "query=" + query))
    if not pages:
        raise ToolError("No Project response.")
    items, project_id = [], None
    for page in pages:
        if page.get("errors"):
            raise ToolError("Project read returned GraphQL errors.")
        project = page["data"]["organization"]["projectV2"]
        if not project or project["title"] != PROJECT_TITLE or project["closed"] or str(project["number"]) != PROJECT_NUMBER:
            raise ToolError("Unexpected or closed Project. No status update.")
        if project_id is not None and project["id"] != project_id:
            raise ToolError("Project identity changed during pagination.")
        project_id = project["id"]
        items.extend(project["items"]["nodes"])
    if project["items"]["pageInfo"]["hasNextPage"]:
        raise ToolError("Project item list is incomplete. No status update.")
    return items


def project_status(items, url):
    matching = [i for i in items if (i.get("content") or {}).get("url", "").lower() == url.lower()]
    if len(matching) != 1 or matching[0].get("isArchived") is not False:
        raise ToolError("Expected exactly one active Project item. Wait for native auto-add or inspect the Project.")
    status = matching[0].get("status")
    if isinstance(status, dict):
        status = status.get("name")
    if status not in {"Backlog", "Todo", "In Progress", "In Review", "Done"}:
        raise ToolError("Unexpected Project status; preserve it and inspect manually.")
    return status


def related_issue(pr, number):
    # This is only a consistency check. The authenticated operator explicitly selects
    # the issue; body text can never select an issue or authorize completion.
    _, name, _, _ = pr_topic(pr)
    selected = pr_issue_number(name, number)
    if not re.search(rf"(?im)^(?:Refs|Closes) #{selected}[ \t]*\r?$", pr["body"]):
        raise ToolError("PR has no explicit Refs or Closes line for the selected issue.")
    return get_issue(selected)


def tracking_plan(args):
    pr = get_pull_request(args.number)
    if getattr(args, "expected_pr", pr) != pr:
        raise ToolError("PR changed since link verification. Run git tifore sync again.")
    pr_topic(pr)
    state = pr["state"]
    if state not in ("OPEN", "MERGED"):
        raise ToolError("Closed without merge: no automatic completion or status change.")
    if args.complete and (state != "MERGED" or args.issue is None):
        raise ToolError("Completion requires a merged PR and explicit --issue.")
    if state == "MERGED":
        require_passing_checks(args.number)
        if args.complete:
            require_merged_push(pr)
        target = "Done"
    else:
        target = "In Progress" if pr["isDraft"] or pr["reviewDecision"] == "CHANGES_REQUESTED" else "In Review"
    items = project_snapshot()
    changes = []
    url = pr_url(args.number)
    old = project_status(items, url)
    if old == "Done" and target != "Done":
        # Reopened PRs can return to review, but native reopening must first reset Done.
        raise ToolError("PR card is Done; review/reopen the card manually before tracking.")
    if old != target:
        changes.append((url, old, target))
    if args.issue is not None:
        selected = related_issue(pr, args.issue)
        if selected["number"] != args.issue:
            raise ToolError("Unexpected issue identity.")
        # Mere references do not complete issues. For partially merged work leave its
        # status untouched. Explicit completion is reserved for an authorized human.
        if state == "OPEN" or args.complete:
            url = issue_url(args.issue)
            old = project_status(items, url)
            if selected["state"] != "OPEN" and target != "Done":
                raise ToolError("Issue is closed. No status changes.")
            if old == "Done" and target != "Done":
                raise ToolError("Issue is already Done. No status changes.")
            if old != target:
                changes.append((url, old, target))
    return changes


def track_pr(args):
    check_repository()
    plan = tracking_plan(args)
    for url, old, new in plan:
        print(f"{url}: {old} -> {new}")
    if not plan:
        print("Project status is already correct. No changes.")
        return 0
    if args.complete:
        print("Done may close the selected issue via the native Project workflow.")
    if args.preview:
        print("Preview only. No Project changes.")
        return 0
    if not args.yes and not confirm("Apply these explicit Project status changes?"):
        print("Cancelled. No changes.")
        return 0
    if tracking_plan(args) != plan:
        raise ToolError("PR, checks or Project changed. Review the plan again.")
    # Each edit targets an exact URL in the designated Project. Partial success
    # is possible; retry recomputes status without duplicating previous changes.
    for url, old, new in plan:
        if project_status(project_snapshot(), url) != old:
            raise ToolError("Project changed during application; inspect the current statuses.")
        gh("project", "item-edit", PROJECT_NUMBER, "--owner", PROJECT_OWNER,
           "--url", url, "--field", "Status", "--value", new)
        print(f"Updated {url}: {new}")
    return 0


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


def cleanup(args):
    check_repository()
    check_origin()
    require_publish_origin()
    flow_version()
    require_flow_sync()
    pr = get_pull_request(args.number)
    topic, name, branch, base = pr_topic(pr)
    if pr["state"] != "MERGED" or not pr.get("mergeCommit") or not pr["mergeCommit"].get("oid"):
        raise ToolError("PR must be merged before cleanup.")
    require_passing_checks(args.number)
    require_clean()
    current = git("branch", "--show-current").stdout.strip()
    if current not in (branch, base):
        raise ToolError("Switch to the merged topic or its parent before cleanup.")
    require_no_other_topic_worktree(branch)
    published = remote_head(branch)
    if published is not None:
        raise ToolError("Remote topic still exists. Delete it on GitHub after merge (or enable auto-delete); retry cleanup.")
    print(f"Plan: fast-forward {base} and remove merged local topic {branch} if present.")
    if args.preview:
        print("Preview only. No fetch, switch or deletion.")
        return 0
    if not args.yes and not confirm("Synchronize the base and delete the verified merged local topic?"):
        print("Cancelled. No changes.")
        return 0
    require_clean()
    if get_pull_request(args.number) != pr or remote_head(branch) is not None:
        raise ToolError("PR or remote changed since confirmation. Review again.")
    require_publish_origin()
    require_no_other_topic_worktree(branch)
    git("fetch", "--prune", "origin", live=True)
    remote = "refs/remotes/origin/" + base
    if not is_ancestor(pr["mergeCommit"]["oid"], remote) or not is_ancestor(pr["headRefOid"], remote):
        raise ToolError("The PR commits are not ancestors of the fetched base. No deletion.")
    if branch_exists(base) and not is_ancestor("refs/heads/" + base, remote):
        raise ToolError("Local base has unmerged commits. No deletion.")
    if branch_exists(branch) and not is_ancestor("refs/heads/" + branch, remote):
        raise ToolError("Local topic has unmerged commits. No deletion.")
    # No worktree deletion or forced branch deletion. Git refuses a branch checked out
    # in another worktree. Keep any existing worktree explicitly.
    if git("branch", "--show-current").stdout.strip() not in (branch, base):
        raise ToolError("Current branch changed. No deletion.")
    require_clean()
    if branch_exists(base):
        git("switch", base, live=True)
        git("merge", "--ff-only", remote, live=True)
    else:
        git("switch", "--create", base, "--track", "origin/" + base, live=True)
    require_clean()
    if branch_exists(branch):
        if not is_ancestor("refs/heads/" + branch, "HEAD"):
            raise ToolError("Topic is not merged into the local base. No deletion.")
        require_no_other_topic_worktree(branch)
        git("flow", topic, "delete", name, "--no-fetch", "--no-remote", "--no-force", "--keep-worktree", live=True)
    print(f"Ready on {base}. No remote branch or worktree directory removed by this command.")
    return 0


def version_branch(args):
    """Only start a reviewed version branch. Never publish or tag here."""
    kind, version = args.command, args.version
    _, suffix = parse_version(version)
    if suffix.startswith("nightly.") or (kind == "hotfix" and suffix):
        raise ToolError("Nightlies use the package workflow. Hotfixes require X.Y.Z.")
    source = "develop" if kind == "release" else "main"
    branch = f"{kind}/{version}"
    check_repository()
    check_origin()
    flow_version()
    require_flow_sync()
    require_clean()
    expected = {"parent": "main", "startPoint": source, "prefix": kind + "/", "tagprefix": "v"}
    for key, value in expected.items():
        if git("config", "--file", str(ROOT / ".gitflow"), "--get",
               f"gitflow.branch.{kind}.{key}").stdout.strip() != value:
            raise ToolError("Unexpected shared version branch configuration")
    tag = "refs/tags/v" + version
    if branch_exists(branch) or git("show-ref", "--verify", "--quiet", tag, check=False).returncode == 0:
        raise ToolError("Version branch or tag already exists locally")
    if git("ls-remote", "--refs", "origin", "refs/heads/" + branch, tag).stdout.strip():
        raise ToolError("Version branch or tag already exists on origin")
    print(f"Plan: {branch} from {source}, PR to main, future tag v{version}")
    if args.preview:
        print("Preview only. No branch or tag created.")
        return 0
    if not args.yes and not confirm("Fetch and start this local version branch?"):
        print("Cancelled.")
        return 0
    git("fetch", "origin", f"refs/heads/{source}:refs/remotes/origin/{source}", live=True)
    head = git("rev-parse", "HEAD").stdout.strip()
    if git("branch", "--show-current").stdout.strip() != source or head != remote_head(source):
        raise ToolError(f"Switch to {source} and fast-forward it before starting.")
    git("flow", kind, "start", version, "--no-fetch", "--no-worktree", live=True)
    if git("branch", "--show-current").stdout.strip() != branch or git("rev-parse", "HEAD").stdout.strip() != head:
        raise ToolError("Unexpected Git Flow result. Inspect the branch and its starting commit.")
    print("Review the CMake version. Open a PR to main with gh. Do not run finish.")
    return 0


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
    flags = [flag for flag in ("--tools-only", "--full", "--format", "--github")
             if getattr(args, flag[2:].replace("-", "_"))]
    return run(sys.executable, "-B", "tools/verify.py", *flags, live=True, check=False).returncode


def parser():
    import tifore_workflow as workflow

    cli = argparse.ArgumentParser(
        prog="git tifore", description="Run git tifore alone to see the next step.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Daily flow: start 12  ->  stage files  ->  pr -m MESSAGE --check  ->  finish.\n"
               "Before your first task: setup, doctor.  Versions: release, hotfix.\n"
               "Focused commands: verify, audit, track-pr, cleanup.\n"
               "Use --preview for a plan and COMMAND -h for options.",
        allow_abbrev=False)
    commands = cli.add_subparsers(dest="command", metavar="COMMAND", title="Daily commands")
    cli.set_defaults(handler=workflow.status)

    def command(name, handler, help_text, **kwargs):
        short_help = {"status", "issue", "start", "pr", "ready", "finish", "check", "sync"}
        if name in short_help:
            kwargs["help"] = help_text
        p = commands.add_parser(name, description=help_text, allow_abbrev=False, **kwargs)
        p.set_defaults(handler=handler)
        return p

    def pr_selector(p):
        p.add_argument("number", nargs="?", type=positive_int, metavar="PR",
                       help="Optional PR number on the current topic")
        p.add_argument("--issue", type=positive_int, help="Override for an unnumbered branch")

    command("status", workflow.status, "Show current work, closing links and next step")
    p = command("issue", lambda a: issue(a) if a.number else issues(a), "List open issues or inspect one",
                aliases=["issues"])
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE")
    p.add_argument("--limit", type=positive_int, default=30)
    p = command("start", workflow.start, "Choose an issue and start its Git Flow branch")
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE")
    p.add_argument("--type", choices=TOPICS)
    actions(p)

    p = command("check", workflow.check, "Run doctor, full local tests and a read-only GitHub audit")
    p.add_argument("--offline", action="store_true", help="Run the full local suite only")
    p.add_argument("--format", action="store_true", help="Require clang-format")
    p = command("pr", workflow.publish, "Publish committed work or fast-forward an existing PR")
    p.add_argument("number", nargs="?", type=positive_int, metavar="ISSUE",
                   help="Defaults to the number in the topic branch")
    p.add_argument("-m", "--message", help="Commit the staged selection first, without adding files")
    p.add_argument("--title", help="Override the proposed title on creation")
    p.add_argument("--summary", action="append", help="Repeat for each new PR summary entry")
    p.add_argument("--test", action="append", default=[], help="Repeat for each actual test")
    p.add_argument("--check", action="store_true", help="Run full local tests before publishing")
    visibility = p.add_mutually_exclusive_group()
    visibility.add_argument("--draft", action="store_true", help="Create a draft")
    visibility.add_argument("--closes", action="store_true",
                            help="Request closure on merge of a new ready PR to the default branch")
    tracking = p.add_mutually_exclusive_group()
    tracking.add_argument("--track", action="store_true", default=None, help="Sync Project cards (default for short form)")
    tracking.add_argument("--no-track", dest="track", action="store_false", help="Skip Project access")
    actions(p)
    p = command("sync", workflow.sync, "Check the issue link and sync both Project cards")
    pr_selector(p)
    actions(p)
    p = command("ready", workflow.ready, "Mark a draft ready and sync both cards")
    pr_selector(p)
    p.add_argument("--no-track", action="store_true", help="Skip Project access")
    p.add_argument("--closes", action="store_true", help="Change the single Refs line to Closes for completed work")
    actions(p)
    p = command("finish", workflow.finish, "Merge a reviewed PR after confirmation, verify CI and clean up")
    pr_selector(p)
    p.add_argument("--preview", action="store_true", help="Only show the plan")
    for kind in ("release", "hotfix"):
        p = command(kind, version_branch, f"Start a local {kind} branch without publishing")
        p.add_argument("version", help="Version without the v prefix")
        actions(p)

    # Focused operations stay available for existing scripts and interrupted runs.
    p = command("setup", setup, "Install the local alias and review Git Flow sync")
    actions(p)
    command("doctor", doctor, "Check installed tools and authentication")
    p = command("verify", verify, "Run selected tests with optional GitHub inventory")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--tools-only", action="store_true", help="Skip native builds")
    choice.add_argument("--full", action="store_true", help="Verify base and RC builds")
    p.add_argument("--format", action="store_true", help="Require clang-format")
    p.add_argument("--github", action="store_true", help="Read GitHub settings")
    command("audit", lambda _: run(sys.executable, "-B", "tools/github_admin.py", "audit",
                                   live=True, check=False).returncode, "Only read GitHub settings")
    p = command("track-pr", track_pr, "Sync an explicit PR, optionally a selected issue")
    p.add_argument("number", type=positive_int)
    p.add_argument("--issue", type=positive_int)
    p.add_argument("--complete", action="store_true", help="Mark the explicit issue Done after checked merge")
    actions(p)
    p = command("cleanup", cleanup, "Clean up a PR merged on GitHub")
    p.add_argument("number", type=positive_int)
    actions(p)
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
