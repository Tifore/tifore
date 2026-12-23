# Versioning and delivery

The numeric version comes from `project(Tifore VERSION …)`. The proposed channels
are stable `X.Y.Z`, `X.Y.Z-alpha.N`, `X.Y.Z-beta.N` and `X.Y.Z-rc.N` with positive
counters. Tags add a leading `v`. Nightly test packages use
`X.Y.Z-nightly.YYYYMMDD.N`, with a calendar date and a positive counter.
No tag is needed for a nightly test. This policy does not promise release dates.

## Version branches

Run `git tifore release 0.1.0-rc.1 --preview` from an up-to-date `develop`,
or `git tifore hotfix 0.0.2 --preview` from an up-to-date `main`. Examples
assume those versions have no local or remote collision. Preview reads the
remote. Without `--preview` the helper requests confirmation before starting
the local Git Flow branch. A normal release starts at develop and targets main.
A hotfix starts at main, targets main and uses a stable version. Neither command
edits CMake, merges, creates a tag or publishes a package.

Update the numeric version where appropriate. Set `TIFORE_PRERELEASE` for
candidate builds. The suffix is a CMake cache option, so a plain checkout uses
the numeric version. Clear the cache option for stable builds. Review and test,
then publish the branch using `git flow publish` and create a PR using
`gh pr create --base main`. Verify its head and destination. Use a merge commit.
Do not run `git flow finish` against protected branches. Back-merge changes
from main into develop using a separate PR. Use manual cleanup for version
branches. `git tifore cleanup` is for ordinary merged topics.

## Package tests

```sh
cmake -S . -B build/Release -DCMAKE_BUILD_TYPE=Release -DTIFORE_PRERELEASE=rc.1
cmake --build build/Release --config Release
ctest --test-dir build/Release -C Release --output-on-failure --no-tests=error
python -B tools/package.py
```

Use a fresh build directory or remove the cache suffix for ordinary builds.
The native package includes `bin/tiforec` (or `.exe`), `version.txt` and `LICENSE`.
Windows uses ZIP, Unix uses tar.gz. The verifier checks the file list, version,
license, checksum and expected executable header (PE, ELF or Mach-O). On the
native host the script exercises the extracted CLI with version and invalid
arguments. Cross-platform release inspection reads archive contents without
executing foreign binaries. Output goes to `build/packages`. Run on a native
runner. A matching checksum detects corruption, it does not authenticate a publisher.
The archive is not a guarantee of byte-identical builds or bundled system runtimes.

The manual **Build packages** workflow takes a version without `v` or an empty
value for the CMake base version. All four native targets build the same
workflow revision. Artifacts expire after seven days. A failed or queued
ARM64 build prevents a complete release. The normal PR matrix stays independent.

## Release gate

1. Review the exact protected main commit, its numeric version and the five
   push jobs. A maintainer can create the intended version tag on that commit
   after approval. Use a lightweight tag or one annotated tag directly pointing
   to that commit. A same-named branch cannot stand in for the tag. Protect
   tag updates and deletions in GitHub settings.
2. Manually run **Verify release or prepare draft** from protected main.
   Supply the version without `v` and keep `draft` off. Use the existing tag.
   The run rebuilds all targets from the same commit, checks the tag and main
   against that commit, verifies push CI and checks the four archives plus
   four checksum files. A missing tag, version mismatch or existing release
   stops the process. A dry run performs no release write.
3. Only for approved candidates, configure the GitHub `release` environment
   with appropriate deployment restrictions and set `TIFORE_ALLOW_RELEASE_DRAFTS`
   to `true`. Select `draft` explicitly. The write job rechecks the evidence,
   uses the existing tag and creates an unpublished draft. Inspect its assets,
   release notes and prerelease flag before publishing through GitHub. If an
   upload fails, inspect the draft manually before taking further action.
4. Public publication and nightly distribution remain manual decisions. The
   daily ARM64 check is validation only. A scheduled nightly publication
   cadence and retention are intentionally undecided. The compiler currently
   has version and help commands only. Do not market it as a working language.
