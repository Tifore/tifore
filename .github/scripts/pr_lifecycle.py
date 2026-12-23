"""Reconcile existing cards in Tifore Development. No code or files from a PR are read."""

import json
import os
import re
import subprocess

from ci_evidence import green_push
from retry_infrastructure import BASE_BRANCHES, GitHub, REPOSITORY

PROJECT = "https://github.com/orgs/Tifore/projects/1"
REPO_URL = "https://github.com/" + REPOSITORY
BOARD = """
query Board($after:String) {
  organization(login:"Tifore") {
    projectV2(number:1) {
      id title url closed
      field(name:"Status") { ... on ProjectV2SingleSelectField { id options { id name } } }
      items(first:50, after:$after) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isArchived
          fieldValueByName(name:"Status") { ... on ProjectV2ItemFieldSingleSelectValue { name } }
          content {
            __typename
            ... on PullRequest { url number state }
            ... on Issue { url number state }
          }
        }
      }
    }
  }
}
"""
PR = """
query Detail($number:Int!) {
  repository(owner:"Tifore",name:"tifore") {
    pullRequest(number:$number) {
      url number state isDraft reviewDecision baseRefName headRefName headRefOid body
      headRepository { nameWithOwner }
      milestone { number }
      mergeCommit { oid }
      latestReviews(first:100) { nodes { state } pageInfo { hasNextPage } }
    }
  }
}
"""
ISSUE = """
query Detail($number:Int!) {
  repository(owner:"Tifore",name:"tifore") {
    issue(number:$number) { url state milestone { number state } }
  }
}
"""
UPDATE = """
mutation Update($project:ID!, $item:ID!, $field:ID!, $option:String!) {
  updateProjectV2ItemFieldValue(input:{projectId:$project,itemId:$item,fieldId:$field,
    value:{singleSelectOptionId:$option}}) { projectV2Item { id } }
}
"""


def graphql(query, **variables):
    result = subprocess.run(["gh", "api", "--hostname", "github.com", "graphql", "--input", "-"],
                            input=json.dumps({"query": query, "variables": variables}),
                            capture_output=True, text=True, encoding="utf-8", timeout=40)
    if result.returncode:
        raise RuntimeError("GraphQL request failed. Check App installation and permissions.")
    payload = json.loads(result.stdout)
    if payload.get("errors") or not payload.get("data"):
        raise RuntimeError("Incomplete GraphQL response")
    return payload["data"]


def board():
    cursor = None
    seen = set()
    cards = {}
    identity = None
    while True:
        project = graphql(BOARD, after=cursor)["organization"]["projectV2"]
        if (not project or project.get("closed") is not False or project["url"] != PROJECT
                or project["title"] != "Tifore Development"):
            raise ValueError("Unexpected project")
        field = project["field"]
        options = {o["name"]: o["id"] for o in field["options"]}
        if not {"Backlog", "Todo", "In Progress", "In Review", "Done"} <= options.keys():
            raise ValueError("Incomplete Status configuration")
        current = (project["id"], field["id"], options)
        if (identity and identity != current) or len(options) != len(field["options"]):
            raise ValueError("Project schema changed or ambiguous option")
        identity = current
        for item in project["items"]["nodes"]:
            obj = item["content"]
            if item["isArchived"] or not obj or obj["__typename"] not in ("PullRequest", "Issue"):
                continue
            url = obj["url"]
            if not url.startswith(REPO_URL + "/"):
                continue
            if url in cards:
                raise ValueError("Duplicate active cards")
            cards[url] = (item["id"], (item["fieldValueByName"] or {}).get("name"), obj["state"])
        page = project["items"]["pageInfo"]
        if not page["hasNextPage"]:
            return identity, cards
        cursor = page["endCursor"]
        if not cursor or cursor in seen:
            raise ValueError("Invalid pagination")
        seen.add(cursor)


def transition(pr, green):
    if pr["baseRefName"] not in BASE_BRANCHES:
        return None
    if pr["state"] == "MERGED":
        return "Done" if green else None
    if pr["state"] != "OPEN":
        return None
    reviews = pr["latestReviews"]
    if reviews["pageInfo"]["hasNextPage"]:
        raise ValueError("Review history requires manual inspection")
    changes = pr["reviewDecision"] == "CHANGES_REQUESTED" or any(
        item["state"] == "CHANGES_REQUESTED" for item in reviews["nodes"])
    return "In Progress" if changes or pr["isDraft"] else "In Review"


def plan(snapshot, number, api, issue=None, complete=False, inherit=False):
    schema, cards = snapshot
    url = f"{REPO_URL}/pull/{number}"
    pr = graphql(PR, number=number)["repository"]["pullRequest"]
    if not pr or pr["url"] != url or url not in cards or pr["state"] != cards[url][2]:
        raise ValueError("Missing or stale PR card")
    merged = pr["state"] == "MERGED"
    green = merged and green_push(api, pr["baseRefName"], (pr["mergeCommit"] or {}).get("oid"))
    status = transition(pr, green)
    if complete and (not issue or status != "Done"):
        raise ValueError("Completion requires an explicit issue and verified post-merge CI")
    if inherit and (not issue or pr["state"] != "OPEN"):
        raise ValueError("Milestone inheritance requires an open PR and explicit issue")
    if not status:
        print(f"PR #{number} unchanged (closed, unsupported base or missing CI evidence)")
        return []
    project, field, options = schema
    changes = []

    def move(link):
        item, old, _ = cards[link]
        if old not in (None, "Backlog", "Todo", "In Progress", "In Review", "Done"):
            raise ValueError("Manual status preserved")
        if old != status:
            changes.append(("status", link, old, status, project, item, field, options[status], pr["headRefOid"]))

    if issue:
        link = f"{REPO_URL}/issues/{issue}"
        if (pr["headRepository"] or {}).get("nameWithOwner") != REPOSITORY:
            raise ValueError("No cross-repository issue changes")
        head = pr.get("headRefName", "")
        numbered = re.match(r"^[^/]+/([1-9][0-9]*)-", head)
        if numbered and int(numbered[1]) != issue:
            raise ValueError("Branch issue number and selected issue disagree")
        if link in cards and cards[link][1] == "Done" and status != "Done":
            raise ValueError("Preserve completed issue until it is reopened on the board")
        if not re.search(rf"(?i)^(?:Refs|Closes) #{issue}[ \t]*\r?$", pr["body"], re.M):
            raise ValueError("Missing explicit issue reference")
        obj = graphql(ISSUE, number=issue)["repository"]["issue"]
        if not obj or obj["url"] != link or link not in cards or cards[link][2] != obj["state"]:
            raise ValueError("Missing or stale issue card")
        if obj["state"] == "OPEN" and (not merged or complete):
            move(link)
        elif merged and not complete:
            print(f"Issue #{issue}: reference verified, no issue change requested (complete=false)")
        if inherit and not pr["milestone"] and obj["milestone"] and obj["milestone"]["state"] == "OPEN":
            changes.append(("milestone", number, obj["milestone"]["number"], pr["headRefOid"]))
    move(url)
    return changes


def execute(change):
    if change[0] == "status":
        _, _, _, _, project, item, field, option, _ = change
        data = graphql(UPDATE, project=project, item=item, field=field, option=option)
        if data["updateProjectV2ItemFieldValue"]["projectV2Item"]["id"] != item:
            raise ValueError("Unexpected Project update response")
    else:
        _, number, milestone, _ = change
        if not os.environ.get("MILESTONE_TOKEN"):
            raise ValueError("Explicit milestone authorization required")
        env = dict(os.environ, GH_TOKEN=os.environ["MILESTONE_TOKEN"])
        subprocess.run(["gh", "api", "--hostname", "github.com", "--method", "PATCH",
                        f"repos/{REPOSITORY}/issues/{number}", "-F", f"milestone={milestone}", "--silent"],
                       check=True, env=env, timeout=30)


def reconcile(number, snapshot, api, apply=False, **intent):
    pending = plan(snapshot, number, api, **intent)
    if not pending:
        print(f"PR #{number}: no updates")
    if apply and any(a[0] == "milestone" for a in pending) and not os.environ.get("MILESTONE_TOKEN"):
        raise ValueError("No milestone token available. No writes attempted.")
    for action in pending:
        print("Apply" if apply else "Preview", *action[:4])
        if apply:
            # GitHub lacks a conditional Project mutation. Reduce the race window per write.
            if action not in plan(board(), number, api, **intent):
                raise ValueError("State changed. Inspect and run again.")
            execute(action)


def positive(raw):
    if raw == "":
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,8}", raw):
        raise ValueError("Expected a positive number")
    return int(raw)


def main():
    env = os.environ
    event = env["GITHUB_EVENT_NAME"]
    if (env["GITHUB_REPOSITORY"] != REPOSITORY or event not in ("schedule", "workflow_dispatch")
            or env["GITHUB_REF"] != "refs/heads/" + env["DEFAULT_BRANCH"]
            or env["DEFAULT_BRANCH"] not in BASE_BRANCHES or env["GITHUB_REF_PROTECTED"] != "true"):
        raise ValueError("Only a protected default branch is trusted")
    manual = event == "workflow_dispatch"
    apply = env["PROJECT_MODE"] == "apply" and (not manual or env.get("DO_APPLY") == "true")
    api = GitHub(env["CI_TOKEN"])
    if env.get("PROJECT_MODE") not in {"preview", "apply"}:
        raise ValueError("Set a recognized Project mode before obtaining access")
    snapshot = board()
    if manual:
        number = positive(env.get("PR_NUMBER", ""))
        if number is None:
            raise ValueError("Choose one PR for a manual run")
        reconcile(number, snapshot, api, apply, issue=positive(env.get("ISSUE_NUMBER", "")),
                  complete=env.get("COMPLETE") == "true", inherit=env.get("INHERIT") == "true")
    else:
        examined = 0
        # Never infer issue authorization from pull request text or a branch name.
        preserved = 0
        for url, (_, status, state) in snapshot[1].items():
            if not url.startswith(REPO_URL + "/pull/") or state not in ("OPEN", "MERGED"):
                continue
            if status not in (None, "Backlog", "Todo", "In Progress", "In Review", "Done"):
                # A manual hold on one PR must not stop scheduled processing of the others.
                preserved += 1
                continue
            if state == "MERGED" and status == "Done":
                continue
            reconcile(positive(url.rsplit("/", 1)[1]), snapshot, api, apply)
            examined += 1
        print(f"Schedule: {examined} eligible PR(s) inspected, {preserved} manual status(es) preserved, mode={env['PROJECT_MODE']}")


if __name__ == "__main__":
    main()
