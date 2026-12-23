# Contributing to Tifore

Start with a clone of the repository or a fork. Review the scripts before running them.
The [French verification guide](docs/development/verification.fr.md) includes expected results.

## First checks

Use Python 3.11+, CMake 4.5.2+ and a C++26 toolchain. A GitHub account is unnecessary
for offline tests. On Windows, Visual Studio 2026 with the C++ workload can provide
the default CMake generator. On Linux and macOS, use `python3`.

```powershell
.\setup.ps1 -Check
python -B tools/verify.py
```

```sh
bash setup.sh --check
python3 -B tools/verify.py
```

The setup check tests the optional developer workflow prerequisites. To install
the repository-local Git alias after review, run `.\setup.ps1` or `bash setup.sh`.
See [developer tools](docs/development/developer-tools.md). Never supply a GitHub App key.

## Guided shortcut

On an ordinary topic in the main repository, `git tifore` suggests the next step.
Try `git tifore start` to choose an issue. After reviewing and staging your files,
`git tifore pr -m "ci: improve checks" --check` commits that selection, tests
it and offers to publish it. Review on GitHub before `git tifore finish`.
See [daily commands](docs/development/developer-tools.md#daily-commands).

## Work on a change

1. Choose one open issue. Start from the latest `develop`. With Git Flow Next use
   `git flow feature start short-description` for a feature. For an ordinary Git
   checkout use `git switch -c feature/short-description`. Fork contributors should
   update from the upstream integration branch first.
2. Add a test for the expected result and one failure case. Check the [C++ policy](docs/development/cpp-quality.md).
3. Run `python -B tools/verify.py` and inspect `git diff --check`. Stage only intended
   files and check `git diff --cached --check`. Do not commit credentials or local exports.
4. Commit, push your topic and open a PR targeting `develop`. State what ran and
   which platforms remain unchecked. The optional helper can prepare the title,
   description and milestone. See the [PR workflow](docs/development/pull-requests.md).
5. Wait for CI and review. Use a merge commit for compatibility with local cleanup.
   Only release and hotfix PRs normally target `main`. Keep issue closure explicit.

Repository administrators can review [Project automation](docs/development/project-automation.md),
[branch protection](docs/development/branch-protection.md) and [release controls](docs/development/releases.md).
