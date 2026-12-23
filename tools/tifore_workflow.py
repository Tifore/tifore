"""Short commands built on the existing, independently usable Git Flow operations."""

import argparse
import json
import re
import sys
import time

import tifore as t


def check(args):
    if not args.offline and t.doctor(args):
        return 1
    return t.verify(argparse.Namespace(full=True, tools_only=False, format=args.format,
                                       github=not args.offline))


def start(args):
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
    return t.start(args)


def head():
    return t.git("rev-parse", "HEAD").stdout.strip()


def on_topic():
    t.check_repository()
    t.check_origin()
    t.require_publish_origin()
    return t.current_topic()


def find_pr(branch, number=None, *, include_merged=False):
    """Never infer a PR from a title, an issue number, a fork or a previous topic."""
    if number is None:
        matches = t.open_prs(branch)
        if not matches and include_merged:
            data = json.loads(t.gh("pr", "list", "--repo", t.REPOSITORY, "--head", branch,
                                   "--state", "merged", "--limit", "100", "--json",
                                   "number,headRefName,headRefOid,isCrossRepository"))
            sha = head()
            matches = [r for r in data if r["headRefName"] == branch and
                       not r["isCrossRepository"] and r["headRefOid"] == sha]
        if not matches:
            return None
        if len(matches) != 1:
            raise t.ToolError("Multiple matching pull requests. Inspect the branch on GitHub.")
        number = matches[0]["number"]
    pr = t.get_pull_request(number)
    if t.pr_topic(pr)[2] != branch:
        raise t.ToolError("PR head differs from the current branch.")
    return pr


def current_pr(args, *, include_merged=False):
    branch = on_topic()[2]
    pr = find_pr(branch, args.number, include_merged=include_merged)
    if not pr:
        raise t.ToolError("No matching PR. Use git tifore pr for committed work.")
    if pr["state"] not in (("OPEN", "MERGED") if include_merged else ("OPEN",)):
        raise t.ToolError("Unexpected PR state. Inspect GitHub before proceeding.")
    return pr


LINKS = """
query Links($number: Int!) {
  repository(owner: "Tifore", name: "tifore") {
    pullRequest(number: $number) {
      headRefOid baseRefName body
      closingIssuesReferences(first: 50) {
        totalCount pageInfo { hasNextPage } nodes { url }
      }
    }
  }
}
"""


def closing_links(pr):
    data = json.loads(t.gh("api", "graphql", "-f", "query=" + LINKS,
                          "-F", f"number={pr['number']}"))
    if data.get("errors"):
        raise t.ToolError("Cannot verify Development links.")
    remote = data["data"]["repository"]["pullRequest"]
    if not remote or any(remote[k] != pr[k] for k in ("headRefOid", "baseRefName", "body")):
        raise t.ToolError("PR changed while verifying Development. Retry git tifore status.")
    links = remote["closingIssuesReferences"]
    if (not links or links["pageInfo"]["hasNextPage"] or links["totalCount"] != len(links["nodes"])
            or any(not node or not node.get("url") for node in links["nodes"])):
        raise t.ToolError("Incomplete Development links. Inspect the PR on GitHub.")
    return {node["url"].lower() for node in links["nodes"]}


def relation(pr, requested=None, *, strict=True, quiet=False):
    """Body text confirms intent. Only a branch or operator selects an issue."""
    name = pr["headRefName"].partition("/")[2]
    markers = re.findall(r"(?im)^(Refs|Closes) #([1-9][0-9]*)[ \t]*\r?$", pr["body"] or "")
    closing = closing_links(pr)
    if not quiet:
        print("PR #{} ({}) -> {}".format(pr["number"], "draft" if pr["isDraft"] else pr["state"],
                                        pr["baseRefName"]))
        print("Development:", json.dumps(sorted(closing)) if closing else "no closing link")
    try:
        issue = t.pr_issue_number(name, requested)
        if len(markers) != 1 or int(markers[0][1]) != issue:
            raise t.ToolError(f"Expected one matching line: Refs #{issue} or Closes #{issue}.")
        closes = markers[0][0].lower() == "closes"
        if closes:
            if pr["isDraft"] or pr["baseRefName"] != t.default_branch():
                raise t.ToolError("Closes requires a ready PR to the default branch.")
            if closing != {t.issue_url(issue).lower()}:
                raise t.ToolError("Missing or unexpected closing link. Check Development and retry.")
            if not quiet:
                print(f"Closes #{issue} on merge to the default branch.")
        else:
            if closing:
                raise t.ToolError("Refs conflicts with a closing link. Inspect Development before merging.")
            if not quiet:
                print(f"Refs #{issue}: reference only. An empty Development section is expected.")
        return issue
    except t.ToolError as error:
        if strict:
            raise
        print("[CHECK]", error)
        return None


def status(args):
    t.check_repository()
    branch = t.git("branch", "--show-current").stdout.strip()
    dirty = bool(t.git("status", "--porcelain").stdout)
    print("Branch:", json.dumps(branch or "detached HEAD"), "|", "uncommitted changes" if dirty else "clean")
    if branch.partition("/")[0] not in t.TOPICS:
        print("Next: git tifore start  (choose an issue)" if branch == "develop" and not dirty else
              "Use git tifore --help to choose a command.")
        return 0
    try:
        branch = on_topic()[2]
        pr = find_pr(branch, include_merged=True)
        if pr is None:
            print("Next: review the files, git add selected paths, then git tifore pr -m MESSAGE."
                  if dirty else "Next: git tifore pr")
            return 0
        print(pr["url"])
        if pr["state"] == "MERGED":
            print("Merged. Next: git tifore finish")
            return 0
        number = relation(pr, strict=False)
        if number is None:
            return 1
        if dirty:
            print("Next: review and commit your changes.")
        elif head() != pr["headRefOid"]:
            print("HEAD differs from the PR. Review with git tifore pr --preview.")
        else:
            print("Next: git tifore ready" if pr["isDraft"] else "Next: review the PR, then git tifore finish")
        return 0
    except t.ToolError as error:
        print("[CHECK]", error)
        print("Run git tifore doctor to inspect your environment.")
        return 1


def track(pr, issue, *, preview=False, yes=False, wait=False):
    args = argparse.Namespace(number=pr["number"], issue=issue, complete=False, preview=preview,
                              yes=yes, expected_pr=pr)
    if wait:
        # Project auto-add can lag behind PR creation. Retry only missing cards.
        for delay in (1, 2, 4):
            urls = {(i.get("content") or {}).get("url") for i in t.project_snapshot()}
            if {pr["url"], t.issue_url(issue)} <= urls:
                break
            time.sleep(delay)
    return t.track_pr(args)


def sync(args):
    pr = current_pr(args)
    issue = relation(pr, args.issue)
    return track(pr, issue, preview=args.preview, yes=args.yes)


def verify_open(pr, sha, branch):
    if (not pr or pr["state"] != "OPEN" or pr["headRefOid"] != sha
            or pr["headRefName"] != branch or head() != sha or on_topic()[2] != branch):
        raise t.ToolError("Local branch and PR no longer match. Review git tifore status.")
    t.require_clean()


def follow_up(number, branch, issue, sha, *, tracking, expected_draft, expected_closes):
    try:
        pr = find_pr(branch, number)
        for delay in (1, 2, 4):
            if pr["headRefOid"] == sha and pr["isDraft"] == expected_draft:
                break
            time.sleep(delay)
            pr = find_pr(branch, number)
        verify_open(pr, sha, branch)
        if pr["isDraft"] != expected_draft:
            raise t.ToolError("Draft state changed.")
        if relation(pr, issue) != issue or expected_closes != requests_closure(pr):
            raise t.ToolError("Issue intent differs from the approved plan.")
        if tracking:
            track(pr, issue, yes=True, wait=True)
    except (t.ToolError, KeyError, TypeError, ValueError) as error:
        raise t.ToolError(f"PR #{number} exists. Follow-up incomplete: {error}. "
                          f"Inspect it, then retry git tifore sync --issue {issue}.") from error
    return 0


def requests_closure(pr):
    return bool(re.search(r"(?im)^Closes #\d+[ \t]*\r?$", pr["body"]))


def ready(args):
    pr = current_pr(args)
    sha, branch = pr["headRefOid"], pr["headRefName"]
    issue = relation(pr, args.issue)
    verify_open(pr, sha, branch)
    change_link = args.closes and not requests_closure(pr)
    if change_link:
        if t.default_branch() != pr["baseRefName"] or t.get_issue(issue)["state"] != "OPEN":
            raise t.ToolError("Closing requires an open issue and a PR to the default branch.")
        print(f"Replace Refs #{issue} with Closes #{issue}. Merging can close this issue.")
    if not pr["isDraft"] and not change_link:
        print("Already ready for review.")
        return 0 if args.no_track else track(pr, issue, preview=args.preview, yes=args.yes)
    if pr["isDraft"]:
        print(f"Mark PR #{pr['number']} ready for review. No merge.")
    if not args.no_track:
        t.project_snapshot()
        print(f"Sync Project cards for PR #{pr['number']} and issue #{issue}.")
    if args.preview:
        return 0
    if not args.yes and not t.confirm("Apply this plan?"):
        print("Cancelled.")
        return 0
    verify_open(pr, sha, branch)
    if find_pr(branch, pr["number"]) != pr or relation(pr, issue, quiet=True) != issue:
        raise t.ToolError("PR changed. Review again.")
    if pr["isDraft"]:
        t.gh("pr", "ready", str(pr["number"]), "--repo", t.REPOSITORY)
        print(f"PR #{pr['number']} marked ready.")
    if change_link:
        latest = find_pr(branch, pr["number"])
        verify_open(latest, sha, branch)
        if (latest["isDraft"] or latest["body"] != pr["body"] or
                t.default_branch() != pr["baseRefName"] or t.get_issue(issue)["state"] != "OPEN"
                or relation(latest, issue, quiet=True) != issue):
            raise t.ToolError("Readiness or PR details changed. Inspect GitHub before retrying --closes.")
        body = re.sub(rf"(?im)^Refs #{issue}(?=[ \t]*\r?$)", f"Closes #{issue}", latest["body"])
        t.gh("pr", "edit", str(pr["number"]), "--repo", t.REPOSITORY, "--body=" + body)
    return follow_up(pr["number"], branch, issue, sha, tracking=not args.no_track,
                     expected_draft=False, expected_closes=change_link or requests_closure(pr))


def propose_text(args, base):
    base_ref = f"refs/remotes/origin/{base}"
    subjects = t.git("log", "--no-merges", "--max-count=11", "--format=%s", f"{base_ref}..HEAD").stdout.splitlines()
    if not subjects:
        raise t.ToolError("No topic commits visible. Commit your changes and check the local origin/develop ref.")
    if not args.title:
        args.title = subjects[0]
    if not args.summary:
        if len(subjects) > 10:
            raise t.ToolError("More than ten commits. Supply --summary to describe the PR.")
        args.summary = list(reversed(subjects))


def staged_change():
    if (t.git("diff", "--name-only").stdout or
            t.git("ls-files", "--others", "--exclude-standard").stdout):
        raise t.ToolError("Review unstaged or new files first. Stage only the intended changes with git add.")
    staged = t.git("diff", "--cached", "--raw", "--no-abbrev", "-z").stdout
    if not staged:
        raise t.ToolError("No staged changes. Use git add or omit -m for already committed work.")
    t.git("diff", "--cached", "--check")
    return staged


def commit_staged(args, branch, sha):
    message = args.message
    if not message.strip() or any(ord(c) < 32 or ord(c) == 127 for c in message):
        raise t.ToolError("Use a nonempty one-line commit message.")
    t.build_pr_body(1, [message], [], False)  # Keep closing keywords out of commit messages.
    staged = staged_change()
    print(t.git("diff", "--cached", "--stat").stdout)
    print("Commit staged files:", json.dumps(message))
    if args.preview:
        print("Preview only. Would commit and then review the publication plan.")
        return False
    if not args.yes and not t.confirm("Commit this selection locally before publication?"):
        print("Cancelled.")
        return False
    if on_topic()[2] != branch or head() != sha or staged_change() != staged:
        raise t.ToolError("Staged changes or topic changed. No commit.")
    t.git("commit", "-m", message, live=True)
    t.require_clean()
    if on_topic()[2] != branch or t.git("rev-parse", "HEAD^").stdout.strip() != sha:
        raise t.ToolError("Unexpected branch after commit. Inspect git status.")
    return True


def check_before_publish(args, sha):
    if not args.check or args.preview:
        return
    t.require_clean()
    if t.verify(argparse.Namespace(full=True, tools_only=False, format=False, github=False)):
        raise t.ToolError("Local tests failed. No publication.")
    t.require_clean()
    if head() != sha:
        raise t.ToolError("HEAD changed during tests. No publication.")
    args.test = [*args.test, "Local git tifore verify --full passed"]


def update_pr(args, pr, issue, sha):
    """Update an existing topic without replacing a PR body or force-pushing."""
    number, branch, before = pr["number"], pr["headRefName"], pr["headRefOid"]
    print("Existing PR:", pr["url"])
    if args.closes or args.draft or args.test:
        raise t.ToolError("Existing PR metadata is preserved. Edit the existing PR on GitHub.")
    relation(pr, issue)
    if pr["state"] != "OPEN":
        raise t.ToolError("Expected an open PR.")
    if before != sha and not t.is_ancestor(before, sha):
        raise t.ToolError("Remote commit is missing or diverged. Inspect the branch before publishing.")
    if not args.preview:
        t.require_clean()
    if args.track:
        t.project_snapshot()
    if before != sha:
        print(f"Fast-forward {branch}: {before[:8]} -> {sha[:8]}. Keep the existing description.")
    if args.track:
        print(f"Sync Project cards for PR #{number} and issue #{issue}.")
    if args.preview:
        print("Preview only. No tests, push or Project changes.")
        return 0
    check_before_publish(args, sha)
    if before == sha:
        if not args.track:
            print("Already published.")
            return 0
        return track(pr, issue, yes=args.yes)
    if not args.yes and not t.confirm("Push these commits and apply the displayed plan?"):
        print("Cancelled.")
        return 0
    if (on_topic()[2] != branch or head() != sha or find_pr(branch, number) != pr
            or t.remote_head(branch) != before):
        raise t.ToolError("The PR or branch changed. No push.")
    relation(pr, issue, quiet=True)
    t.require_clean()
    t.git("push", "origin", f"{sha}:refs/heads/{branch}", live=True)
    if t.remote_head(branch) != sha:
        raise t.ToolError(f"Push sent. Verify the remote branch for PR #{number}.")
    return follow_up(number, branch, issue, sha, tracking=args.track,
                     expected_draft=pr["isDraft"],
                     expected_closes=requests_closure(pr))


def publish(args):
    """The short form handles publication and tracking. Keep scripted calls compatible."""
    _, name, branch, base = on_topic()
    t.flow_version()
    t.require_flow_sync()
    number = t.pr_issue_number(name, args.number)
    sha = head()
    simple = args.title is None and args.summary is None
    if args.track is None:
        args.track = simple
    args.guided = True
    if args.message is not None:
        if not commit_staged(args, branch, sha):
            return 0
        sha = head()
    args.original = (branch, sha)
    if args.check and args.preview:
        print("Will run the full local tests before publication.")
    if simple:
        existing = find_pr(branch)
        if existing:
            return update_pr(args, existing, number, sha)
    if args.title is None or args.summary is None:
        propose_text(args, base)
    if args.closes and args.draft:
        raise t.ToolError("A draft uses Refs. Reserve --closes for completed work.")
    check_before_publish(args, sha)
    if head() != sha or on_topic()[2] != branch:
        raise t.ToolError("Branch changed while preparing the PR. Review again.")
    if not args.closes:
        print(f"Refs #{number}: keep the issue open. Development should have no closing link.")
    else:
        print(f"Closes #{number}: request automatic closure on merge.")
    return t.create_pr(args)


def wait_for_push(pr, attempts=60):
    from github_admin import get
    sha = (pr.get("mergeCommit") or {}).get("oid")
    if not sha or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise t.ToolError("Missing merge SHA. Inspect the PR before cleanup.")
    print("Waiting for the CI push on", sha, flush=True)
    for attempt in range(attempts):
        data = get("actions/workflows/ci.yml/runs", head_sha=sha, branch=pr["baseRefName"],
                   event="push", per_page=100)
        rows = data["workflow_runs"]
        if data["total_count"] != len(rows):
            raise t.ToolError("Incomplete push history.")
        if rows and max(rows, key=lambda row: row["id"])["status"] == "completed":
            t.require_merged_push(pr)
            return
        if attempt + 1 < attempts:
            time.sleep(10)
    raise t.ToolError("Post-merge CI still pending. Inspect Actions and retry git tifore finish.")


def finish(args):
    """Complete a reviewed regular PR. A merged PR only resumes local cleanup."""
    pr = current_pr(args, include_merged=True)
    number, sha, branch = pr["number"], pr["headRefOid"], pr["headRefName"]
    t.require_clean()
    t.flow_version()
    t.require_flow_sync()
    t.require_no_other_topic_worktree(branch)
    if head() != sha:
        raise t.ToolError("Local HEAD differs from the PR. Inspect git tifore status.")
    merging = pr["state"] == "OPEN"
    if merging:
        issue = relation(pr, args.issue)
        if pr["isDraft"]:
            raise t.ToolError("Draft PR. Use git tifore ready when review can begin.")
        if pr["reviewDecision"] in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
            raise t.ToolError("Review is still required. No merge.")
        print(f"Wait for CI, then merge PR #{number} at {sha} into {pr['baseRefName']}.")
    else:
        print(f"PR #{number} is already merged. Resume checks and cleanup only.")
    print(f"Verify post-merge CI, fast-forward {pr['baseRefName']} and remove the merged local {branch}.")
    if args.preview:
        print("Preview only. No merge, fetch, switch or deletion.")
        return 0
    if merging:
        if not sys.stdin.isatty() or input(f"Type MERGE {number} to approve this plan: ") != f"MERGE {number}":
            raise t.ToolError("Merge not confirmed.")
        t.run("gh", "pr", "checks", str(number), "--repo", t.REPOSITORY, "--watch", "--fail-fast", live=True)
        t.require_passing_checks(number)
        verify_open(pr, sha, branch)
        if find_pr(branch, number) != pr or relation(pr, issue) != issue:
            raise t.ToolError("PR changed. Review again before merging.")
        t.gh("pr", "merge", str(number), "--repo", t.REPOSITORY, "--merge", "--match-head-commit", sha)
        print(f"Merge requested for PR #{number}.")
    elif not t.confirm("Run post-merge checks and clean up this merged branch?"):
        print("Cancelled.")
        return 0
    try:
        merged = find_pr(branch, number)
        if merged["state"] != "MERGED" or merged["headRefOid"] != sha:
            raise t.ToolError("Merge not verified yet.")
        wait_for_push(merged)
        if head() != sha or on_topic()[2] != branch:
            raise t.ToolError("Local topic changed. Inspect it before cleanup.")
        return t.cleanup(argparse.Namespace(number=number, preview=False, yes=True))
    except (t.ToolError, KeyError, ValueError, RuntimeError) as error:
        raise t.ToolError(f"PR #{number}: {error} Check GitHub and git status before resuming.") from error
