"""Verify a main release candidate. A draft can be created only by explicit opt-in."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from ci_evidence import green_push
from retry_infrastructure import GitHub, REPOSITORY, valid_sha

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from package import TARGETS, package_name, verify_archive
from versions import source_version, verify_version


def validate_candidate(tag, sha, api, root=ROOT):
    if not tag.startswith("v") or not valid_sha(sha):
        raise ValueError("Expected vX.Y.Z and a full SHA")
    suffix = verify_version(tag[1:], root)
    if suffix.startswith("nightly."):
        raise ValueError("Nightly builds stay in the package workflow")
    # Require the tag to exist. Resolve both lightweight and annotated tags.
    reference = api("git/ref/tags/" + tag)
    if reference.get("ref") != "refs/tags/" + tag:
        raise ValueError("Unexpected tag reference")
    obj = reference["object"]
    if obj["type"] == "tag" and valid_sha(obj["sha"]):
        annotated = api("git/tags/" + obj["sha"])
        if annotated.get("tag") != tag or annotated.get("sha") != obj["sha"]:
            raise ValueError("Annotated tag identity mismatch")
        obj = annotated["object"]
    if (obj["type"] != "commit" or obj["sha"] != sha
            or api("git/ref/heads/main")["object"]["sha"] != sha):
        raise ValueError("The tag, workflow revision and current main must match")
    if not green_push(api, "main", sha):
        raise ValueError("No complete successful CI push on main at this revision")
    return suffix


def check_assets(folder, version):
    names = [package_name(version, target) for target in TARGETS]
    expected = set(names) | {name + ".sha256" for name in names}
    if {p.name for p in folder.iterdir()} != expected:
        raise ValueError("Missing or unexpected release assets")
    for target, name in zip(TARGETS, names):
        verify_archive(folder / name, target, version)
    return [str(folder / name) for name in sorted(expected)]


def finish(tag, sha, folder, draft, api, env):
    if (env["GITHUB_REPOSITORY"] != REPOSITORY or env["GITHUB_REF"] != "refs/heads/main"
            or env["GITHUB_EVENT_NAME"] != "workflow_dispatch" or env["GITHUB_REF_PROTECTED"] != "true"):
        raise ValueError("Use a manual run on protected main")
    suffix = validate_candidate(tag, sha, api)
    releases = subprocess.check_output(["gh", "api", "--paginate", "--slurp",
                                        f"repos/{REPOSITORY}/releases?per_page=100"], text=True)
    if any(entry["tag_name"] == tag for page in json.loads(releases) for entry in page):
        raise ValueError("A release already exists for this tag")
    assets = check_assets(folder, tag[1:])
    if not draft:
        print("Dry run passed. No release created.")
        return
    if env.get("ALLOW_DRAFTS") != "true":
        raise ValueError("Draft creation is disabled")
    command = ["gh", "release", "create", tag, "--repo", REPOSITORY, "--verify-tag", "--draft",
               "--title", "Tifore " + tag, "--generate-notes"]
    if suffix:
        command.append("--prerelease")
    subprocess.run([*command, *assets], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--draft", action="store_true")
    mode.add_argument("--check-packages", action="store_true",
                      help="Inspect four packages without a GitHub token, tag or release")
    args = parser.parse_args()
    if args.check_packages:
        version = os.environ.get("REQUESTED") or source_version(ROOT)
        verify_version(version, ROOT)
        checked = check_assets(Path("assets"), version)
        print(f"Checked {len(checked)} files for {version}. No tag or release requested.")
        sys.exit(0)
    finish(os.environ["RELEASE_TAG"], os.environ["GITHUB_SHA"], Path("assets"),
           args.draft, GitHub(os.environ["GH_TOKEN"]), os.environ)
