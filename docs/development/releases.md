# Local packages

`git tifore check` builds temporary packages for the source version and a release
candidate. The checks verify archive contents, the target architecture, checksums
and the compiler version. They do not publish anything.

To inspect a local archive, see `python -B tools/package.py --help`. Use an
isolated output directory under `build/`. Only use binaries from trusted sources.
See [CI](continuous-integration.md) for the automated checks.
