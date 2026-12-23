# Contributing to Tifore

A documentation change or a small regression test makes a good first contribution.
Fork the repository on GitHub, then clone **your fork**. Its remote should be named
`origin`. Target `develop` in `Tifore/tifore` when you open a pull request.

## Getting started

Run scripts only in a checkout you trust. Local checks work without signing in.
Use Python 3.11+ and Git. Native builds also require CMake 4.5.2+, CTest and a
C++26 compiler. On Windows, use a Visual Studio installation with the C++ workload.
On macOS and Linux, replace `python` with `python3`.

```sh
python -B tools/verify.py --tools-only
```

You can use plain Git and GitHub, or install the optional clone-local helper with
`.\setup.ps1` on Windows or `bash setup.sh` on Linux and macOS. The helper uses
GitHub CLI for online commands. See the [English](docs/development/developer-tools.md)
and [French](docs/development/developer-tools.fr.md) guides.

## A small change

1. Choose an issue, or explain the problem in your PR. Start from the latest
   upstream `develop`. With the helper, `git tifore start` lists available issues.
2. Keep the change focused. Add tests for the expected behavior and an error case
   when changing the compiler. See [C++ quality](docs/development/cpp-quality.md).
3. Run `git tifore test` for the native tests or `git tifore check` for the full suite.
   Without the helper, `python -B tools/verify.py --full` runs the same full suite.
4. Stage only the intended files. Inspect `git diff --cached` and
   `git diff --cached --check`. Keep credentials, generated builds and local exports out.
5. Follow the [pull request guide](docs/development/pull-requests.md). State what
   you tested and which platforms you could not check. Wait for CI and review.
