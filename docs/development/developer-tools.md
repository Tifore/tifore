# Git Tifore

[Français](developer-tools.fr.md) · [Contributing](../../CONTRIBUTING.md)

## Setup

Choose one command in a trusted Windows checkout.

| Command | Scope |
| --- | --- |
| `.\setup.ps1` | Python 3.11+, Git and a repository-local `git tifore` alias |
| `.\setup.ps1 -Full` | Also GitHub CLI, Git Flow Next, CMake and CTest 4.5.2+, Ninja, LLVM for clang-format and Visual Studio 18+ x64 C++ tools |
| `.\setup.ps1 -Full -SkipNative` | Skip Visual Studio, CMake, Ninja and LLVM |
| `.\setup.ps1 -Full -Check` | Report missing tools only, without installing anything |

Setup uses WinGet for common tools, checks the Git Flow Next archive against
its SHA-256, refreshes the session and adds missing tool folders to the user
PATH where needed.

### Windows C++ tools

Run `.\setup.ps1 -Full` and check the target before answering `y`.
Microsoft installers run in quiet mode. Downloads can be large and Windows
may ask for elevation.

- `[INSTALL]` downloads the stable Microsoft Build Tools bootstrapper.
- `[MODIFY]` adds missing x64 C++ tools and the Windows SDK.
- `[RECOVER]` retries an incomplete, unambiguous stable Build Tools 18
  installation at the registered path and tries modifying it if needed.
  Setup verifies Microsoft signatures before launching the installers.
- If the installation remains incomplete, type `REPAIR` to allow one repair.
  This may reset local settings. Enter stops the procedure. Setup never
  uninstalls an instance automatically.
- `[RESTART]` means you must restart Windows and rerun the same command.
  `[REVIEW]` or `[BLOCKED]` indicates a problem. Look for the local log
  path on the `[LOG]` line if available.

`.\setup.ps1 -Full -Check` checks the inventory and SDK files without installing.
Use `git tifore test` to verify a real build and run tests.

If Git resolves a legacy Git Flow, the `[FLOW]` line shows the direct command
for the verified binary. Setup leaves Git and custom aliases unchanged.

Use `.\setup.ps1 -Repair` or `-Full` after moving a checkout. Only a generated
local alias pointing at a missing Python interpreter can be replaced. Inspect
it with `python -B tools/tifore.py setup --repair --preview`. Setup preserves
custom aliases and never signs in to GitHub.

On Linux or macOS use `bash setup.sh`. Use `--check` for inspection and
`--full` to include GitHub CLI and Git Flow Next. Git Flow is optional for the public helper.

With Python available, `python -B tools/tifore.py setup` installs the alias directly.
Use `python3` on Unix. The alias runs code from your current checkout. Review
changes before executing it. No shell profile changes are required.

## Daily commands

| Task | Command |
| --- | --- |
| Local status, help or tool versions | `git tifore`, `git tifore help pr`, `git tifore doctor` |
| Configure and compile | `git tifore build` or `git tifore build --release` |
| Build and run native tests | `git tifore test` or `git tifore test --release` |
| Test scripts without CMake | `git tifore verify --tools-only` |
| Check compilers, tests and packaging locally | `git tifore check` |
| Check formatting or rewrite tracked compiler sources | `git tifore format` or `git tifore format --apply` |

Use CMake 4.5.2+, CTest and a C++26 toolchain. Set `TIFORE_CMAKE` to the path
of your CMake executable if needed. The compiler builds in `build/local/Debug`
or `build/local/Release`. The full suite uses temporary directories. Formatting
requires clang-format. No GitHub login is needed for these local commands.

## From issue to review

Sign in with `gh auth login` for online commands. Use your own direct personal
fork as `origin`, or a writable Tifore checkout. Both fetch and push URLs must
identify that same repository on github.com. For other workflows, use
[ordinary Git and GitHub](pull-requests.md).

`git tifore issue` lists open issues. `git tifore issue 42` describes issue 42
if it exists. `git tifore start` lets you select an issue. It uses the shared
branch conventions and fetches the latest official `develop` into a local
tracking ref, leaving your fork's default branch alone. It never creates a fork.

After editing and staging your files, review `git diff --cached`. For example:

```sh
git tifore pr -m "docs: explain local builds" --check
```

The helper commits only the staged selection, runs local checks and asks before
publishing. A failed check keeps the commit local. Resume with `git tifore pr --check`.
You can also commit normally. `git tifore pr --preview` on a committed branch
inspects the plan without publishing. With `-m --preview` only the commit is previewed.

A new PR uses the last commit subject unless you pass `--title` and `--summary`.
Repeat `--summary` and `--test` as needed. Numbered branches add a `Refs` line.
An unnumbered branch such as `docs/setup` can be submitted without an issue.
Use `--draft` to start a draft and `git tifore ready` to request review.
Use `git tifore pr` again to publish further commits. Existing descriptions are preserved.
The helper never force-pushes, merges PRs or sets shared board fields.

After a merge, `git tifore cleanup --preview` shows the local plan.
`git tifore cleanup` requires your exact PR head and a commit present in upstream
`develop` before removing the local topic. It leaves the remote branch alone.
A squash or rebase can require manual cleanup.
