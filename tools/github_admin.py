"""Read the Tifore repository state. Only protect --apply can create a new ruleset."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".github/scripts"))
from ci_evidence import green_push
from retry_infrastructure import CI_JOBS, REPOSITORY, valid_sha

REPO = "repos/" + REPOSITORY


def gh_api(path, *, payload=None, pages=False):
    args = ["gh", "api", "--hostname", "github.com", path]
    if pages:
        args += ["--paginate", "--slurp"]
    if payload is not None:
        args += ["--method", "POST", "--input", "-"]
    result = subprocess.run(args, text=True, encoding="utf-8", capture_output=True, timeout=60,
                            input=json.dumps(payload) if payload is not None else None)
    if result.returncode:
        raise RuntimeError(f"GitHub could not access {path.split('?')[0]}. Check gh auth status and permissions.")
    return json.loads(result.stdout)


def get(path, **params):
    from urllib.parse import urlencode
    return gh_api(REPO + "/" + path + ("?" + urlencode(params) if params else ""))


def inventory():
    from github_audit import inventory as read_inventory
    read_inventory(gh_api)


def ruleset(branch, integration=None):
    if branch not in ("develop", "main") or (integration is None and branch != "main"):
        raise ValueError("Invalid rule target")
    if integration is not None and (type(integration) is not int or integration <= 0):
        raise ValueError("Invalid rule target")
    proposal = {
        "name": "Tifore - protect " + branch, "target": "branch", "enforcement": "active",
        "conditions": {"ref_name": {"include": ["refs/heads/" + branch], "exclude": []}},
        "rules": [
            {"type": "deletion"}, {"type": "non_fast_forward"},
            {"type": "pull_request", "parameters": {
                "required_approving_review_count": 0, "dismiss_stale_reviews_on_push": False,
                "require_code_owner_review": False, "require_last_push_approval": False,
                "required_review_thread_resolution": True}},
        ]}
    if integration is None:
        proposal["name"] = "Tifore - main PR guard"
    else:
        proposal["rules"].append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": [{"context": name, "integration_id": integration}
                                       for name in sorted(CI_JOBS)]}})
    return proposal


def inspect_branch(branch):
    info = gh_api(REPO)
    if info["full_name"] != REPOSITORY or not info.get("permissions", {}).get("admin"):
        raise ValueError("Expected repository administrator rights")
    current = get("branches/" + branch)
    sha = current["commit"]["sha"]
    if not valid_sha(sha):
        raise ValueError("Unexpected branch revision")
    pages = gh_api(REPO + "/rulesets?includes_parents=true&per_page=100", pages=True)
    records = [row for page in pages for row in page]
    details = [get("rulesets/" + str(row["id"])) if row.get("source_type") == "Repository" else row
               for row in records]
    effective = get("rules/branches/" + branch)
    return dict(branch=branch, sha=sha, protected=current["protected"], rulesets=details, effective=effective)


def verified_guard(state):
    """Recognize only our own active main PR guard. Other live rules require review."""
    if state["branch"] != "main" or not state["protected"]:
        return False
    expected = ruleset("main")
    found = [r for r in state["rulesets"] if r["name"] == expected["name"]]
    if len(found) != 1:
        return False
    guard = found[0]
    if (guard.get("source_type") != "Repository" or guard.get("source") != REPOSITORY
            or not guard.get("id") or guard.get("bypass_actors") != []
            or any(guard.get(k) != expected[k] for k in ("conditions", "target", "enforcement"))):
        return False
    effective = state["effective"]
    if {r.get("ruleset_id") for r in effective} != {guard["id"]}:
        return False
    if {r["type"] for r in effective} != {r["type"] for r in expected["rules"]}:
        return False
    parameters = next(r for r in effective if r["type"] == "pull_request").get("parameters", {})
    return all(parameters.get(k) == v for k, v in expected["rules"][2]["parameters"].items())


def propose(state, bootstrap=False):
    branch, sha = state["branch"], state["sha"]
    if bootstrap and branch != "main":
        raise ValueError("Only main supports a preliminary PR rule")
    if "rulesets" not in state or "effective" not in state:
        raise ValueError("Incomplete ruleset inventory")
    names = {row["name"] for row in state["rulesets"]}
    guarded = verified_guard(state)
    reserved = {"Tifore - protect " + branch}
    if branch == "main":
        reserved.add("Tifore - main CI")
        if not guarded:
            reserved.add("Tifore - main PR guard")
    if names & reserved or ((state["protected"] or state["effective"]) and not (guarded and not bootstrap)):
        raise ValueError("Existing protection or matching ruleset. Inspect manually, nothing overwritten.")
    if bootstrap:
        if green_push(get, branch, sha):
            raise ValueError("Main already has passing CI. Use protect main without --bootstrap.")
        commit = get("git/commits/" + sha)
        if commit.get("sha") != sha or not valid_sha(commit["tree"]["sha"]):
            raise ValueError("Unexpected main revision")
        tree = get("git/trees/" + commit["tree"]["sha"], recursive=1)
        if (tree.get("truncated") is not False or tree.get("sha") != commit["tree"]["sha"]
                or not tree.get("tree")):
            raise ValueError("Incomplete main tree. Cannot confirm whether CI exists.")
        if any(item["path"] == ".github/workflows/ci.yml" for item in tree["tree"]):
            raise ValueError("Main already contains ci.yml. Wait for a green push and use protect main.")
        return ruleset("main")
    if not green_push(get, branch, sha):
        raise ValueError("First obtain the five passing push jobs on this branch")
    data = get(f"commits/{sha}/check-runs", per_page=100, filter="latest")
    if data["total_count"] != len(data["check_runs"]):
        raise ValueError("Incomplete check inventory")
    checks = [r for r in data["check_runs"] if r["name"] in CI_JOBS and r["conclusion"] == "success"
              and (r.get("app") or {}).get("slug") == "github-actions" and r["head_sha"] == sha]
    if {r["name"] for r in checks} != CI_JOBS or len({r["app"]["id"] for r in checks}) != 1:
        raise ValueError("Missing or ambiguous GitHub Actions checks")
    desired = ruleset(branch, checks[0]["app"]["id"])
    if guarded:
        desired["name"] = "Tifore - main CI"
        desired["rules"] = [r for r in desired["rules"] if r["type"] == "required_status_checks"]
    return desired


def protect(branch, apply, bootstrap=False):
    state = inspect_branch(branch)
    with tempfile.NamedTemporaryFile("w", prefix="tifore-rules-", suffix=".json",
                                     encoding="utf-8", delete=False) as backup:
        json.dump(state, backup, indent=2)
    print("Local ruleset inventory:", backup.name)
    desired = propose(state, bootstrap)
    if bootstrap:
        print("PR guard only. No required CI checks until main has a verified green push.")
    print(json.dumps(desired, indent=2))
    if not apply:
        print("Preview only. No GitHub writes.")
        return
    if input(f"Type PROTECT {branch} to create this ruleset: ") != "PROTECT " + branch:
        raise ValueError("Cancelled")
    if inspect_branch(branch) != state or propose(state, bootstrap) != desired:
        raise ValueError("The plan changed. Inspect again.")
    created = gh_api(REPO + "/rulesets", payload=desired)
    print("Created ruleset", created["id"])
    active = get("rules/branches/" + branch)
    types = {row["type"] for row in active if row.get("ruleset_id") == created["id"]}
    if not {rule["type"] for rule in desired["rules"]} <= types:
        raise ValueError("Created, but not confirmed active. Inspect GitHub before proceeding.")

    print("Confirmed active rule types:", ", ".join(sorted(types)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("audit")
    plan = commands.add_parser("protect")
    plan.add_argument("branch", choices=("main", "develop"))
    plan.add_argument("--bootstrap", action="store_true", help="Preliminary main PR guard before first green push")
    plan.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "audit":
            inventory()
        else:
            protect(args.branch, args.apply, args.bootstrap)
    except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
