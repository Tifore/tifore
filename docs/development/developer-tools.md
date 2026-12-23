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
inspect `git status` before proceeding. Use ordinary Git Flow for forks and support branches. The version commands
are documented in [version branches](releases.md).

## Daily commands

Use `git tifore` for read-only guidance about the current branch and PR.
`git tifore help` works without a GitHub connection. `git tifore help pr`
shows the options for one command. See the [French walkthrough](developer-tools.fr.md).

| Task | Command |
| --- | --- |
| List open issues, or show one | `git tifore issue` or `git tifore issue 12` |
| Choose an issue and prepare its branch | `git tifore start` or `git tifore start 12` |
| Check tools, full builds and GitHub settings | `git tifore check` |
| Run only the full local suite | `git tifore check --offline` |
| Commit staged files, test and publish | `git tifore pr -m "ci: improve checks" --check` |
| Publish already committed work | `git tifore pr` |
| Check links and correct Project cards | `git tifore sync` |
| Exit draft and sync cards | `git tifore ready` |
| Merge a reviewed PR and clean up | `git tifore finish` |

## From a branch to a pull request

Select intended files explicitly in your IDE or with `git add`. The optional
`-m` inspects the index, runs `git diff --cached --check` and proposes a local
commit. It rejects unstaged changes and new files outside the selection.
`--preview` with `-m` stops at the proposed commit. Without `-m`, previews
can query GitHub but never commit, test or publish. If testing fails after
a commit, fix the problem locally. An existing commit survives a cancelled
publication. Omit `-m` when resuming publication.

`git tifore pr` uses the issue number in the topic, the configured base, the
latest commit subject and up to ten non-merge commit subjects since the local
remote-tracking base. Review the proposed text. Add `--summary` for longer
histories. New PRs inherit the issue milestone. `--check` runs the full local
suite and reports success in a new PR body only after the suite has passed.
A new PR without test evidence says "Not run".

For an existing PR, the short form offers a normal fast-forward push of the
committed work. It preserves the description, milestone and draft state.
It refuses a diverged history or a changed remote and never force-pushes.
Use `git tifore sync` to retry only the Project step after native auto-add.

The longer scripted form is still available.

```sh
git tifore pr 12 --title "ci: improve checks" --summary "Exercise the offline checks" --test "Tests passed locally" --preview
```

With an explicit title or summary, this command only creates a new PR and
keeps tracking opt-in via `--track`. The short form syncs by default. Both
support `--no-track` for contributors without Project access. New drafts use
`--draft`. A read or permission failure after publication leaves a real PR.
Inspect the URL before retrying.

## Issue intent and tracking

`Refs #12` keeps work open. An empty Development section is expected.
`git tifore pr --closes` is for a new, complete, non-draft PR targeting the
default branch. For an existing PR, `git tifore ready --closes` explicitly
requests replacement of a single matching Refs line after checking the
current description and issue. It can also mark a draft ready. Avoid
simultaneous description edits. GitHub operations are separate, so check the
PR after any partial failure. Never request closure for incomplete work.

`git tifore sync` discovers the PR on the current topic. For older branches
without a number, pass `--issue 12`. The body must contain a single matching
Refs or Closes line. The helper also checks GitHub's closing issue URLs,
including manual links. A missing, conflicting or ambiguous link stops the
guided operation. A body alone never selects a card.

Open drafts and PRs requiring changes move to In Progress. Other ready PRs
move to In Review. Project updates require access to Tifore Development.
Use `git tifore track-pr 27 --issue 12` for explicit tracking by number.
`track-pr` without `--issue` still only targets the PR. `--complete` is a
separate explicit action on a merged PR after checking its push CI. It may
close the issue through native automation. The optional
[server workflow](project-automation.md) is independent of the local commands.

## Finish or resume

Review the PR first. `git tifore finish --preview` explains the plan.
`git tifore finish` requires the current regular topic, clean files, the
expected PR head, a ready PR and a typed confirmation such as `MERGE 27`.
It waits for checks, checks the five CI jobs, rereads the PR and uses
`gh pr merge --merge --match-head-commit`. It never uses an administrator
override. GitHub enforces the active branch rules.

The helper waits for push CI on the exact merge commit before running
local cleanup. It relies on GitHub to delete the remote branch. On a
timeout or failure, inspect Actions. Run `git tifore finish` again from the
same branch to resume after a verified merge. A PR already merged on GitHub
cannot be merged again by this operation. No automatic issue completion is
added. For manual merges, the original cleanup command is also available.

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
branch creation, ordinary-topic PR publication, guided Project tracking and
verified post-merge local cleanup. Project changes require an authenticated
maintainer. See [version branches](releases.md) for the release and hotfix helpers and
[Project automation](project-automation.md) for the optional server workflow.
Use normal Git commands for forks and support branches.

Run the isolated tests with:

```sh
python3 -B tools/tifore.py verify --tools-only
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
