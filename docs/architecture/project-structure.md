# Project Structure

This document describes the current repository structure
and the planned organization of Tifore.

## Current structure

- `compiler/` — Native compiler implementation.
- `compiler/src/` — Compiler source files.
- `compiler/CMakeLists.txt` — Compiler build configuration.
- `docs/` — Project documentation.
- `examples/` — Example Tifore programs.
- `tests/` — Automated tests.
- `CMakeLists.txt` — Root build configuration.
- `.gitflow` — Shared Git workflow configuration.
- `.gitignore` — Files excluded from version control.
- `README.md` — English project overview.
- `README.fr.md` — French project overview.
- `LICENSE` — Apache License 2.0.

## Planned structure

- `compiler/include/` — Compiler headers.
- `docs/architecture/` — Compiler and repository architecture.
- `docs/language/` — Language specification and documentation.
- `docs/development/` — Development and contribution guides.
- `.github/workflows/` — Continuous integration workflows.
- `stdlib/` — Tifore standard library.
- `runtime/` — Runtime components, if required.

Planned directories and components will be introduced
progressively as the project develops.
