"""Contributions from a personal fork or a writable Tifore checkout."""

import argparse
from dataclasses import dataclass
import json
import re
import sys
from urllib.parse import urlencode

import tifore as t

UPSTREAM = "https://github.com/Tifore/tifore.git"
BASE = "refs/tifore/develop"


@dataclass(frozen=True)
class Source:
    repo: str
    login: str

    def head(self, branch):
        return branch if self.repo.lower() == t.REPOSITORY.lower() else f"{self.login}:{branch}"


def api(path):
    return json.loads(t.gh("api", "--hostname", "github.com", path))


def remote_name(url):
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([a-z0-9][a-z0-9-]*/[a-z0-9_.-]+?)(?:\.git)?/?", url, re.I)
    if not match or match[1].split("/")[1] in (".", ".."):
        raise t.ToolError("Use a standard github.com HTTPS or SSH remote without embedded credentials.")
    return match[1].lower()


def origin():
    names = []
    for flags in (("--all",), ("--push", "--all")):
        values = t.git("remote", "get-url", *flags, "origin").stdout.splitlines()
        if len(values) != 1:
            raise t.ToolError("Expected one fetch and push URL for origin.")
        names.append(remote_name(values[0]))
    if names[0] != names[1]:
        raise t.ToolError("Fetch and push must point to the same repository.")
    return names[0]


def source(*, write=False):
    """A same-named branch in another fork is never a match."""
    repo = origin()
    t.require_auth()
    login = api("user")["login"]
    data = api("repos/" + repo)
    if data["full_name"].lower() != repo or not re.fullmatch(r"[a-zA-Z0-9-]+", login):
        raise t.ToolError("Unexpected GitHub account or repository.")
    if repo != t.REPOSITORY.lower():
        if (not data.get("fork") or data["owner"]["type"] != "User"
                or data["owner"]["login"].lower() != login.lower()
                or repo.split("/")[0] != login.lower()
                or (data.get("parent") or {}).get("full_name", "").lower() != t.REPOSITORY.lower()):
            raise t.ToolError("Set origin to your personal fork of Tifore/tifore.")
    if write and ((data.get("permissions") or {}).get("push") is not True or data.get("archived")):
        raise t.ToolError("No push access. Use your own fork as origin, then try again.")
    return Source(repo, login)


def fetch_base():
    # Keep the fork's develop and its tracking branch untouched.
    url = t.git("ls-remote", "--get-url", UPSTREAM).stdout.strip()
    if remote_name(url) != t.REPOSITORY.lower():
        raise t.ToolError("Git rewrites the Tifore URL to another repository.")
    t.git("fetch", "--no-tags", UPSTREAM, f"refs/heads/develop:{BASE}", live=True)
    return t.git("rev-parse", "--verify", BASE).stdout.strip()


def head():
    return t.git("rev-parse", "HEAD").stdout.strip()


def topic():
    t.check_repository()
    return t.current_topic()[2]


def approved(args, question):
    if args.preview:
        print("Preview only. No changes.")
        return False
    return args.yes or t.confirm(question)


def status(_args):
    t.check_repository()
    branch = t.git("branch", "--show-current").stdout.strip()
    dirty = bool(t.git("status", "--porcelain").stdout)
    print("Branch:", json.dumps(branch or "detached HEAD"), "|", "uncommitted changes" if dirty else "clean")
    if dirty:
        print("Next: inspect git status and stage only the intended changes.")
    elif branch in ("main", "develop"):
        print("Next: git tifore start  (choose an issue)")
    elif branch.split("/", 1)[0] in t.TOPICS:
        print("Next: git tifore pr --preview  (inspect the proposed contribution)")
    else:
        print("Use git tifore help to choose a command.")
    return 0


def start(args):
    t.check_repository()
    if args.number is None:
        if not sys.stdin.isatty() or args.yes:
            raise t.ToolError("Supply the issue number, e.g. git tifore start 12.")
        t.issues(argparse.Namespace(limit=30))
        answer = input("Issue number (Enter to cancel): ").strip().lstrip("#")
        if not answer:
            return 0
        if not re.fullmatch(r"[1-9][0-9]*", answer):
            raise t.ToolError("Expected a positive issue number.")
        args.number = int(answer)
    repo = source(write=True)
    selected = t.get_issue(args.number)
    t.print_issue(selected)
    branch = t.branch_plan(selected, args.type)[2]
    t.require_clean()
    if t.branch_exists(branch) or t.remote_head(branch):
        raise t.ToolError("This branch already exists. Review it before starting.")
    print(f"Start {branch} from Tifore/tifore:develop. Publish later to {repo.repo}.")
    if not approved(args, "Fetch develop and create this local branch?"):
        return 0
    if origin() != repo.repo or t.remote_head(branch):
        raise t.ToolError("The destination changed. Review it before starting.")
    base = fetch_base()
    t.require_clean()
    t.git("switch", "--no-track", "--create", branch, base, live=True)
    print("Next: edit, stage your files, then git tifore pr -m MESSAGE --check.")
    return 0


@dataclass(frozen=True)
class Pull:
    number: int
    sha: str
    draft: bool


def pull_request(repo, branch, *, merged=False):
    params = urlencode(dict(state="closed" if merged else "open",
                            head=f"{repo.repo.split('/')[0]}:{branch}", per_page=100))
    rows = api(f"repos/{t.REPOSITORY}/pulls?{params}")
    if not isinstance(rows, list) or len(rows) >= 100:
        raise t.ToolError("Cannot verify all matching pull requests.")
    if merged:
        rows = [r for r in rows if r.get("merged_at") and r["head"]["sha"] == head()]
    if not rows:
        return None
    if len(rows) != 1:
        raise t.ToolError("Ambiguous PR. Inspect your branch on GitHub.")
    row = rows[0]
    if (row["user"]["login"].lower() != repo.login.lower()
            or row["head"]["ref"] != branch
            or (row["head"]["repo"] or {}).get("full_name", "").lower() != repo.repo
            or row["base"]["ref"] != "develop"
            or row["base"]["repo"]["full_name"].lower() != t.REPOSITORY.lower()
            or row["state"] != ("closed" if merged else "open")
            or type(row["number"]) is not int or row["number"] < 1):
        raise t.ToolError("PR author, source or destination differs. Inspect GitHub before proceeding.")
    return Pull(row["number"], row["head"]["sha"], row["draft"])


def check_context(repo, branch, sha):
    if topic() != branch or head() != sha or origin() != repo.repo:
        raise t.ToolError("Local branch, commit or destination changed. Review and retry.")


def staged_change():
    if (t.git("diff", "--name-only").stdout or
            t.git("ls-files", "--others", "--exclude-standard").stdout):
        raise t.ToolError("Review unstaged or new files first. Stage only the intended changes with git add.")
    staged = t.git("diff", "--cached", "--raw", "--no-abbrev", "-z").stdout
    if not staged:
        raise t.ToolError("No staged changes. Use git add or omit -m for already committed work.")
    t.git("diff", "--cached", "--check")
    return staged


def commit_staged(args, branch, sha, repo):
    message = args.message
    if not message.strip() or any(ord(c) < 32 or ord(c) == 127 for c in message):
        raise t.ToolError("Use a nonempty one-line commit message.")
    t.build_pr_body(None, [message], [])  # Keep closing keywords out of commit messages.
    staged = staged_change()
    print(t.git("diff", "--cached", "--stat").stdout)
    print("Commit staged files:", json.dumps(message))
    if args.preview:
        print("Preview only. Would commit and then review the publication plan.")
        return False
    if not args.yes and not t.confirm("Commit this selection locally before publication?"):
        print("Cancelled.")
        return False
    check_context(repo, branch, sha)
    if staged_change() != staged:
        raise t.ToolError("Staged changes or topic changed. No commit.")
    t.git("commit", "-m", message, live=True)
    t.require_clean()
    if topic() != branch or t.git("rev-parse", "HEAD^").stdout.strip() != sha:
        raise t.ToolError("Unexpected branch after commit. Inspect git status.")
    return True


def publish(args):
    branch = topic()
    repo = source(write=True)
    number = t.pr_issue_number(branch.partition("/")[2], args.number)
    if number and t.get_issue(number)["state"] != "OPEN":
        raise t.ToolError("The selected issue is closed.")
    pr = pull_request(repo, branch)
    remote = t.remote_head(branch)
    if pr and (pr.sha != remote or args.draft or args.title or args.summary or args.test):
        raise t.ToolError("Existing PR detected. Verify its head and omit creation-only options.")
    sha = head()
    if remote and remote != sha and not t.is_ancestor(remote, sha):
        raise t.ToolError("Remote branch differs. Fetch and review before publishing.")
    if args.message is not None:
        if not commit_staged(args, branch, sha, repo):
            return 0
        sha = head()
    t.require_clean()
    check_context(repo, branch, sha)
    if pr:
        print(f"PR #{pr.number} already exists. Keep its description and draft status.")
    else:
        subject = t.git("log", "-1", "--format=%s").stdout.strip()
        title = args.title if args.title is not None else subject
        if not title.strip() or not title.isprintable():
            raise t.ToolError("Supply a printable, single-line title.")
        summaries = args.summary or [subject]
        t.build_pr_body(None, [title], [])
        body = t.build_pr_body(number, summaries, args.test)
        print("New draft" if args.draft else "New PR", json.dumps(title))
        print(body)
    print(f"{repo.repo}:{branch} at {sha[:12]} -> {t.REPOSITORY}:develop")
    if args.check:
        print("Full local checks required before publication.")
    if args.preview:
        print("Preview only. No tests, commit, push or PR change.")
        return 0
    if args.check:
        if t.verify(argparse.Namespace(full=True)):
            raise t.ToolError("Checks failed. Local commits kept. No publication.")
        if not pr:
            body = t.build_pr_body(number, summaries, [*args.test, "Local git tifore check passed"])
    if pr and remote == sha:
        print(f"Already up to date. https://github.com/{t.REPOSITORY}/pull/{pr.number}")
        return 0
    if not approved(args, "Publish the displayed commit and create or update this PR?"):
        return 0
    base = fetch_base()
    if t.is_ancestor(sha, base):
        raise t.ToolError("No new commits to propose.")
    if t.git("merge-base", base, sha, check=False).returncode:
        raise t.ToolError("Your branch and develop have no verified common history.")
    if (source(write=True) != repo or pull_request(repo, branch) != pr
            or t.remote_head(branch) != remote):
        raise t.ToolError("GitHub state changed. No push. Review again.")
    if number and t.get_issue(number)["state"] != "OPEN":
        raise t.ToolError("Issue changed. No push.")
    check_context(repo, branch, sha)
    t.require_clean()
    if remote != sha:
        t.git("push", "origin", f"{sha}:refs/heads/{branch}", live=True)
    if origin() != repo.repo or t.remote_head(branch) != sha:
        raise t.ToolError("Cannot verify the published branch. Inspect it before retrying.")
    if pr:
        print(f"Published to https://github.com/{t.REPOSITORY}/pull/{pr.number}")
    else:
        cmd = ["pr", "create", "--repo", t.REPOSITORY, "--head", repo.head(branch),
               "--base", "develop", "--title=" + title, "--body=" + body]
        if args.draft:
            cmd.append("--draft")
        try:
            print("Created:", t.gh(*cmd).strip())
        except t.ToolError as error:
            raise t.ToolError("Branch published. Check GitHub and retry git tifore pr without -m.") from error
    return 0


def ready(args):
    branch, sha = topic(), head()
    repo = source(write=True)
    t.require_clean()
    pr = pull_request(repo, branch)
    if not pr or pr.sha != sha:
        raise t.ToolError("Publish your current commit with git tifore pr first.")
    if not pr.draft:
        print("Already ready for review.")
        return 0
    print(f"Submit your draft #{pr.number} at {sha[:12]} for review.")
    if approved(args, "Mark this draft ready?"):
        check_context(repo, branch, sha)
        t.require_clean()
        if source(write=True) != repo or pull_request(repo, branch) != pr:
            raise t.ToolError("PR changed. Review again.")
        t.gh("pr", "ready", str(pr.number), "--repo", t.REPOSITORY)
        print(f"PR #{pr.number} submitted for review.")
    return 0


def cleanup(args):
    branch, sha = topic(), head()
    repo = source()
    t.require_clean()
    t.require_no_other_topic_worktree(branch)
    pr = pull_request(repo, branch, merged=True)
    if not pr:
        raise t.ToolError("No merge verified for this branch and exact commit.")
    print(f"Return to develop and remove only the local branch {branch} for PR #{pr.number}.")
    if not approved(args, "Fetch develop, verify ancestry and clean up locally?"):
        return 0
    base = fetch_base()
    check_context(repo, branch, sha)
    t.require_clean()
    if not t.is_ancestor(sha, base):
        raise t.ToolError("Commit not contained in develop. Keep the local branch for manual review.")
    if t.branch_exists("develop"):
        if not t.is_ancestor("refs/heads/develop", base):
            raise t.ToolError("Local develop diverged. No branch deleted.")
        t.git("switch", "develop", live=True)
        t.git("merge", "--ff-only", base, live=True)
    else:
        t.git("switch", "--no-track", "--create", "develop", base, live=True)
    if (head() != base or t.git("branch", "--show-current").stdout.strip() != "develop"
            or t.git("rev-parse", "refs/heads/" + branch).stdout.strip() != sha):
        raise t.ToolError("Branch changed during cleanup. No deletion attempted.")
    t.require_clean()
    t.git("branch", "-d", "--", branch, live=True)
    return 0
