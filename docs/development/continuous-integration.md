# Continuous integration

## Pull requests and integration builds

`CI` builds and runs CTest on Windows x64 (MSVC), Linux x64 (GCC), and
macOS x64 (Apple Clang). Windows and Linux test Debug and Release in
separate jobs; macOS tests both configurations in one job. All five job
names are kept stable for future required status checks.

## Nightly ARM64 validation

`Nightly ARM64` targets native Apple Silicon (`macos-26`) and runs both
Debug and Release every day at 04:17 Europe/Paris. Scheduled runs validate
`develop`, including if the default branch changes to `main`. GitHub may
delay or skip scheduled executions under load. A manual run can be
requested from Actions > Nightly ARM64 > Run workflow, selecting `develop`.
The selected commit is pinned for the run, including targeted re-runs.
This is a validation workflow, not a downloadable nightly release.
The CMake installation and build/test scripts are shared with regular CI.

## Confirmed infrastructure failures

`Retry CI infrastructure` scans recent runs twice an hour, at minutes 07
and 37, and can also be started manually on the default branch. Manual runs
preview eligible jobs by default; uncheck `dry_run` to request re-runs.

A re-run is requested only for the expected macOS job when GitHub reports
the exact hosted-runner acquisition failure, no steps started, all other
expected jobs succeeded, and the source is still current. Only the newest
run per workflow, event, head repository and branch is considered. Fork
runs, closed or ambiguous PRs, stale sources, ordinary build/test errors,
unknown cancellations and unrecognized job layouts are not retried.
A minimum 10-minute cooldown and a 24-hour age limit apply. GitHub's run
attempt number allows at most five additional attempts per original run,
including any manual re-runs. Successful jobs are not re-run. An exhausted
or unrecognized failure must be investigated manually.

The automation uses the ephemeral repository token with scoped Actions
write, Checks read, Contents read and Pull Requests read permissions. It
runs only on the trusted default branch of Tifore/tifore and never checks
out pull request code with that token. It does not publish releases or
change issues, branches, labels or PR statuses. The retry policy has
isolated tests with a simulated API; no actual re-run is requested during
those tests. Run them locally with:

```sh
python3 -B .github/scripts/test_retry_infrastructure.py
```

GitHub scheduling, annotation availability and runner capacity are external
constraints; a successful retry request is not a guarantee of runner
availability. Scheduled workflows can be disabled by GitHub after extended
repository inactivity. To stop automated re-runs, disable the retry workflow
in Actions; ordinary CI and nightly validation remain separate.

## Release checks and scheduling evidence

Linux Debug discovers all offline tests under `tools/tests` and `.github/scripts`.
Each native Release job installs and smoke-tests the local package. A separate
[manual package workflow](releases.md) retains artifacts. The ARM64 nightly checks
its package locally without publishing it.

To inspect scheduled runs, open the Actions tab of the repository.
For a run ID, inspect `gh run view ID --json event,headSha,attempt,conclusion,jobs`.
Compare the attempted job, source revision and runner acquisition annotation.
A manually dispatched run does not establish that the schedule fired. Queue
delays do not prove a compiler failure. Retain the five-retry ceiling and leave
download, compilation and test failures for manual diagnosis.

## Validation on a new checkout

Debug jobs on Windows and Linux and the combined macOS Intel job run
`python -B tools/tests/check_onboarding.py`. It creates a disposable repository
whose path contains a space, checks preview, repeats local setup and runs
`git tifore doctor`. It does not install system packages or contact GitHub.
Use `python3` on POSIX. This is separate from testing a new machine without
the prerequisites installed.

A retry now rechecks the run identity and the source revision immediately
before requesting a new attempt. A compilation, download or test failure
continues to require investigation. Manual Project statuses such as Blocked
are preserved during scheduled scans without stopping other eligible PRs.
