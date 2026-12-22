# Tifore developer helper

The optional `git tifore` command is a local wrapper around Git, Git Flow Next
and GitHub CLI. It is not the Tifore compiler, a global plugin, or a replacement
for Git Flow. Contributors can use the normal tools directly.

## Requirements and setup

- Python 3.11 or newer (standard library only).
- Git and Git Flow Next 2.1.0 or newer; legacy git-flow is not supported.
- GitHub CLI (`gh`) and a user-authenticated session for issue reads.

### Start without Python

Run the bootstrap from a trusted checkout. On Windows (PowerShell):

```powershell
.\setup.ps1 -Check
.\setup.ps1
```

On Linux and macOS (Bash):

```sh
bash setup.sh --check
bash setup.sh
```

The check modes report missing tools without installing anything, changing PATH
or creating an alias. Normal setup asks before each installation: WinGet on
Windows, apt/dnf on Linux, and Homebrew on macOS, if already available. Existing
supported tools are kept. Unsupported package managers, insufficient Python
versions in distribution repositories, and missing package managers require
manual setup. Package managers may request their own permissions or confirmation.
The scripts do not install Homebrew, change package repositories or upgrade
existing supported tools.

When needed, Git Flow Next 2.1.0 is downloaded from its official GitHub release
with the SHA-256 digest pinned per platform and architecture. No existing binary
is overwritten. Windows offers a separate confirmation to add its per-user
directory to PATH. Linux/macOS install to `~/.local/bin` and print a PATH command;
no shell startup file is edited. If Git resolves legacy git-flow, resolve PATH
before retrying. Reopen the terminal after installation if needed and run setup
again. A missing tool or incomplete installation returns a nonzero exit code.

After the dependencies are present, the script delegates local configuration to
the Python helper and runs its doctor. Authentication is separate: use
`gh auth login` if needed. CMake, Ninja, LLVM and an IDE are not installed by
these scripts.

### Configure manually with an existing Python

Install the alias **for this clone only**. On Windows use `python`; on Linux
and macOS use `python3` (or your installed Python 3):

```sh
python3 tools/tifore.py setup --preview
python3 tools/tifore.py setup
```

Setup previews the local Git alias and any required `.gitflow` synchronization,
then asks for confirmation before writing. It will not overwrite an existing
unrelated alias, install executables, modify PATH or enable Git Flow hooks.
`--yes` explicitly approves local changes; `--preview` is read-only. The alias
runs the script from the checked-out branch, so only run it on code you trust.
When Python is moved or removed, review the alias manually before reinstalling.
If you do not want the alias, invoke `python3 tools/tifore.py` directly.

```sh
git tifore doctor
```

Doctor checks Git, Python, the git-flow-next version, shared configuration and
GitHub CLI authentication. The CMake and Ninja PATH checks are advisory because
CLion may use bundled executables. Follow the diagnostic messages if a tool is
missing or `gh auth login` is required. No package is downloaded automatically.

## From an issue to a branch

```sh
git tifore issues
git tifore issue 12
git tifore start 12 --preview
git tifore start 12 --type chore
```

The helper reads the issue from Tifore/tifore. It proposes a regular topic type
from its labels (bug, CI, build, refactoring, performance, maintenance, experimental,
enhancement, documentation, testing, in that order), defaulting to `feature`.
Testing and documentation labels often describe secondary work in a feature,
so they no longer override enhancement.
The issue number and normalized title form the branch name. `--type` overrides
that suggestion. The shared `.gitflow` file remains the source of truth for the
branch type, prefix and base. If the mapping differs from the expected regular
workflow, the helper stops rather than guessing.

The preview performs no branch change. The real start requires explicit
confirmation, a clean working tree and the canonical repository as `origin`.
It checks for duplicate local and remote topic names, fetches `develop`, permits
only a fast-forward of the local base, and delegates topic creation to the real
`git flow <type> start` command. It never resets a divergent branch, stashes
changes, publishes a branch or mutates an issue. If there is a partial failure,
inspect `git status` before proceeding. Fork-based guided start, release/hotfix
and support flows are not implemented yet; use normal Git Flow for these cases.

## From committed work to a pull request

Commit your changes normally. To preview the PR (including the issue's
milestone and the real destination from .gitflow):

```sh
git tifore pr 12 --title "chore: improve developer workflow" --summary "Add guided pull request creation" --test "Offline helper tests passed" --preview
```

Repeat `--summary` and `--test` for multiple entries. If no test is supplied,
the generated description says "Not run"; never claim unperformed tests.
The issue number may be omitted on a numbered branch such as
`chore/12-developer-workflow`. An explicit conflicting number is rejected.
Use `--draft` if review is not yet requested.

Remove `--preview` when you have reviewed the plan and the working tree is
clean. The helper confirms before publishing through Git Flow Next and
uses GitHub CLI to create the PR. No force push, fork creation, merge or
automatic commit is performed. If the branch is already published at the
same commit, publication is skipped. If the remote differs, reconcile
manually first. Existing open PRs are reported instead of recreated or edited.
If GitHub creation fails after publication, check GitHub before retrying.
The preview makes read-only remote requests; it does not fetch or push.
The actual publish checks for committed work not yet in the target branch
and revalidates the topic and remote after confirmation.

By default, the description contains `Refs #12`: a reference, not a
Development closing link. Only request `--closes` when that issue is fully
addressed and the target is GitHub's default branch. The helper refuses
`--closes` for draft PRs or a non-default destination. When `main` becomes
the default branch, ordinary PRs to `develop` must use references until an
explicit lifecycle policy exists. Always review issue state and PR links
on GitHub. Labels and Project auto-add remain the responsibility of the
configured GitHub workflows. Project synchronization and cleanup are described below; merging remains
a separate GitHub operation.

## Track a pull request in Tifore Development

Authorized maintainers can sync the Project status (first preview):

```sh
git tifore track-pr 20 --issue 12 --preview
git tifore track-pr 20 --issue 12
```

Open ready PRs move to In Review, while drafts or changes-requested PRs
move to In Progress. The PR card is selected by its exact URL.
An issue card is updated only if the maintainer explicitly passes its number
and the PR contains the matching reference. PR body text never selects an
issue or authorizes closing one. Reopened cards reset through the native
Project workflow; an unexpected Done card is preserved for manual review.
Closed-without-merge PRs are not marked Done by this helper.

Add `--track` to the PR creation command to request the same Project update
immediately after creation. This is opt-in because not every contributor
has organization Project write access. Native Project automation adds the
cards; if it is still processing, wait briefly and retry `track-pr`.
The GitHub CLI session must already have the appropriate project scope and
permissions. A missing permission never prompts for or stores a token.

On a merged PR, `track-pr` checks the five CI matrix jobs and updates the PR
card to Done. The optional `--complete` also requires a successful CI push
on the exact merge commit before completing the issue. A reference alone
does not complete the issue. Only when
the intended work is fully completed and explicitly approved, run
`git tifore track-pr <pr-number> --issue <issue-number> --complete --preview`,
then remove preview after reviewing the plan. Done may close that issue via
native automation. Never use `--complete` for issue #12 while more lifecycle
work is planned. Missing or unsuccessful required CI jobs, missing or
archived cards, unrelated issues and stale plans stop the update.
If a later edit fails, rerun the plan to update only remaining items.
The helper does not write to unrelated cards.

Native Project workflows still operate independently. The privileged
server-side automation for PR events outside this helper, including forks,
is not implemented; no GitHub App or broad token is introduced here.
Only regular same-repository topics targeting their configured parent
are supported in this increment.

## Clean up after a checked merge

After merging on GitHub and deleting the remote topic branch (or enabling
automatic deletion in repository settings):

```sh
git tifore cleanup 20 --preview
git tifore cleanup 20
```

The preview never fetches, switches or deletes. The real command requires a
merged PR and successful CI, a clean working tree, and the topic or parent
checked out. It fetches and prunes remote-tracking references, checks that
both PR head and merge commit are ancestors of the parent, verifies no
unmerged local commits in the topic or parent, fast-forwards the parent
and delegates local deletion to Git Flow Next without force, remote
deletion or worktree directory removal. It refuses cleanup if a different
worktree has checked out the topic, the published branch still exists, or
the PR merge was a squash/rebase that does not retain the original commits.
Resolve exceptional cases manually; there is no reset or force-delete.

## Scope and tests

The helper implements onboarding, diagnostics, issue inspection, guided local
branch creation, ordinary-topic PR publication, opt-in Project tracking and
verified post-merge local cleanup. Project changes require an authenticated
maintainer. See [version branches](releases.md) for the release and hotfix helpers and
[Project automation](project-automation.md) for the optional server workflow.
Use normal Git commands for forks and support branches.

Run the isolated tests with:

```sh
python3 -B tools/tests/test_tifore.py
```

The Linux Debug CI job runs these tests and the Bash bootstrap tests; macOS
Intel also runs the Bash tests. Windows Debug runs the PowerShell bootstrap
tests. No installation, download,
authentication or PATH change occurs in these tests.

```sh
bash -n setup.sh
bash tools/tests/test_setup.sh
```

```powershell
.\tools\tests\test_setup.ps1
```

The helper is intended for Windows, Linux and macOS; real terminal
setup/start tests must be confirmed on each platform.

## Verification and administration

Run `git tifore verify --full --github` for the local suite followed by a
read-only GitHub inventory. Without the alias use `python -B tools/verify.py --full --github`.
Omit `--github` to work offline. Run `git tifore audit` for the inventory only.
A complete inventory can still contain pending workflows and unverified settings.

`--full` adds an isolated rc.1 build and channel validation to the base build.
Use `--tools-only` instead for Python and bootstrap tests. Use `--format`
when clang-format is on PATH. Refer to [branch protection](branch-protection.md)
before proposing a ruleset. Standard contributions require no App credentials.
