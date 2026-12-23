# Local packages

`git tifore check` builds temporary packages for the source version and a release
candidate. The checks verify archive contents, the target architecture, checksums
and the compiler version. They do not publish anything.

To inspect a local archive, see `python -B tools/package.py --help`. Use an
isolated output directory under `build/`. Only use binaries from trusted sources.
See [CI](continuous-integration.md) for the automated checks.

## Package rehearsal

A manual **Build packages** run can use the current base version or an explicit
candidate such as `0.0.1-rc.1` when the CMake base is 0.0.1. It creates temporary
Actions artifacts and needs no tag. The four targets are Windows x64, Linux x64,
macOS x64 and macOS ARM64. Each runner packages the same installed files twice,
checks byte equality with normalized metadata, then runs the extracted native
compiler. This checks repeatable packaging of identical files. Compiler binaries
from independent builds can differ.

The inventory job inspects exactly four archives and their four checksums without
running any downloaded executable. For a local check, place just those eight files
in `assets/`, set `REQUESTED` to the matching version and run
`python -B .github/scripts/release.py --check-packages`. This command cannot create
a release or draft. The separate release workflow retains its existing tag, CI,
branch and approval checks. A successful package run does not publish a version.

Version suffixes are `alpha.N`, `beta.N`, `rc.N` and `nightly.YYYYMMDD.N` with positive
counters and a valid Gregorian date. The plain numeric version has no suffix.
A scheduled ARM64 check does not publish a nightly package.
