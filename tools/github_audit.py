"""Operator diagnostics for the Tifore organization. This module has no write calls."""

import re
from urllib.parse import quote

REPO = "repos/Tifore/tifore"
WORKFLOWS = ("nightly-arm64.yml", "retry-infrastructure.yml", "pr-lifecycle.yml",
             "package.yml", "release.yml", "pr-labels.yml", "ci.yml")
SCHEDULED = set(WORKFLOWS[:3])
APP_NAME = "tifore-project-automation"
REQUIRED = {"metadata": "read", "issues": "read", "pull_requests": "read",
            "checks": "read", "organization_projects": "write"}


def find_app(client, installations, api):
    """Distinguish a missing installation from a response that omits client_id."""
    matches, candidates = [], []
    for item in installations:
        if (item.get("account") or {}).get("login", "").casefold() != "tifore":
            continue
        slug = item.get("app_slug", "")
        seen_client = item.get("client_id")
        if not seen_client and re.fullmatch(r"[a-z0-9-]+", slug) and (
                slug.startswith(APP_NAME) or "organization_projects" in item.get("permissions", {})):
            try:
                public = api("apps/" + slug)
            except RuntimeError:
                public = {}
            if (public.get("id") and public["id"] == item.get("app_id")
                    and public.get("slug") == slug and
                    (public.get("owner") or {}).get("login", "").casefold() == "tifore"):
                seen_client = public.get("client_id")
        if client and seen_client and client == seen_client:
            matches.append(item)
        elif slug.startswith(APP_NAME):
            candidates.append((item, "different client ID" if seen_client and client else "unverified identity"))
    if len(matches) == 1:
        return "matched", matches[0]
    if len(matches) > 1 or len(candidates) > 1:
        return "ambiguous", None
    if candidates:
        return candidates[0][1], candidates[0][0]
    if not installations:
        return "no installations returned", None
    return "no confirmed match", None


def inspect_app(api):
    client = None
    try:
        pages = api(REPO + "/actions/variables?per_page=100", pages=True)
        variables = {v["name"]: v["value"] for p in pages for v in p["variables"]}
        client = variables.get("TIFORE_PROJECT_APP_CLIENT_ID")
        print("App client ID configured:", bool(client))
        mode = variables.get("TIFORE_PROJECT_MODE", "")
        print("Project mode:", mode if mode in ("preview", "apply") else ("disabled" if not mode else "invalid"))
        print("Release drafts enabled:", variables.get("TIFORE_ALLOW_RELEASE_DRAFTS") == "true")
        if client and client.isdigit():
            print("[CHECK] A numeric App ID is different from the Client ID.")
    except RuntimeError:
        print("[UNKNOWN] Cannot read repository Actions variables.")
    try:
        pages = api("orgs/Tifore/installations?per_page=100", pages=True)
        installs = [item for page in pages for item in page["installations"]]
    except RuntimeError:
        print("[UNKNOWN] Cannot list organization installations. Check organization access.")
        return
    if not pages or pages[0].get("total_count", len(installs)) != len(installs):
        print("[UNKNOWN] Incomplete organization installation list.")
        return
    state, app = find_app(client, installs, api)
    print("Project App installation:", state)
    if state != "matched":
        print("[CHECK] Inspect the existing App before registering anything.")
        print("https://github.com/organizations/Tifore/settings/apps")
    if not app:
        print("https://github.com/organizations/Tifore/settings/installations")
        return
    if isinstance(app.get("id"), int):
        print("https://github.com/organizations/Tifore/settings/installations/" + str(app["id"]))
    selected = app.get("repository_selection")
    print("Tifore App candidate:", app.get("app_slug"), "| repository selection:", selected)
    if selected != "selected" or app.get("suspended_at"):
        print("[CHECK] Require an active installation limited to the intended repository.")
    permissions = app.get("permissions", {})
    missing = [key for key, level in REQUIRED.items() if permissions.get(key) != level]
    extras = sorted(key for key, access in permissions.items() if key not in REQUIRED and access in ("write", "admin"))
    if missing or extras:
        print("[CHECK] Permission differences:", sorted(missing + extras))
    print("[MANUAL] Verify private ownership, only Tifore/tifore selected, and the exact OIDC workflow policy.")


def inspect_workflows(api, default):
    try:
        present = {row["name"] for row in api(REPO + "/contents/.github/workflows?ref=" + quote(default, safe=""))
                   if row.get("type") == "file"}
    except RuntimeError:
        present = None
    try:
        pages = api(REPO + "/actions/workflows?per_page=100", pages=True)
        workflows = {w["path"]: w["state"] for p in pages for w in p["workflows"]}
    except RuntimeError:
        workflows = {}
    for name in WORKFLOWS:
        if present is not None and name not in present:
            print(f"[PENDING] {name} absent from {default}. Check again after integration.")
            continue
        state = workflows.get(".github/workflows/" + name, "registration unknown")
        print(f"{name}: {state}")
        if name not in SCHEDULED:
            continue
        try:
            runs = api(REPO + f"/actions/workflows/{name}/runs?event=schedule&per_page=3")
        except RuntimeError:
            print("  [UNKNOWN] Scheduled run history unavailable.")
            continue
        rows = [r for r in runs["workflow_runs"] if r.get("event") == "schedule"]
        if not rows:
            print("  [PENDING] No scheduled runs visible. Manual runs do not count.")
        for row in rows:
            print(" ", row["created_at"], row["conclusion"] or row["status"],
                  "attempt", row["run_attempt"], row["html_url"])


def inventory(api):
    info = api(REPO)
    if info["full_name"] != "Tifore/tifore":
        raise ValueError("Wrong repository")
    default = info["default_branch"]
    print("Default branch:", default, "| Admin:", info.get("permissions", {}).get("admin", "unknown"))
    print("Automatic branch deletion:", info.get("delete_branch_on_merge", "unknown"))
    for branch in ("develop", "main"):
        data = api(REPO + "/branches/" + branch)
        print(branch, data["commit"]["sha"], "protected:", data["protected"])
        if not data["protected"]:
            option = " --bootstrap" if branch == "main" else ""
            print(f"  [PLAN] python -B tools/github_admin.py protect {branch}{option}")
    inspect_workflows(api, default)
    inspect_app(api)
    print("Read-only audit complete. No repository settings were changed.")
