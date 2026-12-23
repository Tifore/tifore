# Project Structure

This document describes the current repository structure
and the planned organization of Tifore.

## Current structure

- `.github/workflows/` and `.github/scripts/` — CI, Project automation and release controls.
- `cmake/` — Target-scoped C++ quality settings.
- `compiler/include/` — Header templates. Generated headers belong in the build tree.
- `docs/architecture/` — Project structure and [diagnostics](diagnostics.md).
- `docs/development/` — Contribution, release and administration guides.
- `tools/` and `tools/tests/` — Developer commands, local verification and offline tests.
- `setup.ps1` and `setup.sh` — Optional developer environment setup.
- `compiler/` — Native compiler implementation.
- `compiler/src/` — Compiler source files.
- `compiler/CMakeLists.txt` — Compiler build configuration.
- `docs/` — Project documentation.
- `tests/` — Automated tests.
- `CMakeLists.txt` — Root build configuration.
- `.gitflow` — Shared Git workflow configuration.
- `.gitignore` — Files excluded from version control.
- `README.md` — English project overview.
- `README.fr.md` — French project overview.
- `LICENSE` — Apache License 2.0.

## Planned structure

- `examples/` — Example Tifore programs.
- `docs/language/` — Language specification and documentation.
- `stdlib/` — Tifore standard library.
- `runtime/` — Runtime components, if required.

Planned directories and components will be introduced
progressively as the project develops.
