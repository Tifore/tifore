# Pull Request Workflow

Tifore uses Git Flow Next with two permanent branches:

- `main`: released versions.
- `develop`: integration of ongoing development.

## Start work

Create a topic branch from the appropriate base using Git Flow Next.
For example, to start documentation maintenance:

```sh
git switch develop
git pull --ff-only origin develop
git flow chore start document-pr-workflow
```

The optional [developer helper](developer-tools.md) can inspect issues and create
a focused topic branch with Git Flow Next. The manual workflow remains supported.

Keep each branch focused on one task. The shared `.gitflow` file defines
the branch types, their parents and their merge strategies.

## Open a pull request

Commit your changes and publish the topic branch:

```sh
git flow publish
```

Alternatively, use `git tifore pr` with explicit title, summary and tests to
preview and publish in one guided step, as described in the
[developer helper guide](developer-tools.md).

Open a pull request on GitHub and check the destination.

- Regular development branches, including `feature/`, `bugfix/`,
  `docs/`, `ci/`, `chore/`, `build/` and `test/`, target `develop`.
- Release and hotfix branches target `main`. Their changes must also be
  integrated back into `develop` when appropriate.

Write a clear title and describe the changes and tests.
Link any relevant issue and use the same milestone when applicable.
A reference such as `Refs #3` identifies related work without declaring
the issue complete.

Automatic labels are configured in `.github/labeler.yml`.
Branch prefixes describe the purpose of the changes, and changed paths
identify affected areas. Manually assigned labels are preserved.

## Review and merge

Wait for the required builds and tests to pass. The current CI covers
Windows x64, Linux x64 and macOS Intel x64, in Debug and Release.
A separate [nightly workflow](continuous-integration.md) validates macOS ARM64.
Resolve any issues before merging.

Merge using a merge commit on GitHub rather than running
`git flow finish` locally for a regular pull request.

After the merge, delete the topic branch on GitHub and synchronize
the local repository. For the example branch above:

```sh
git switch develop
git pull --ff-only origin develop
git flow chore delete document-pr-workflow --fetch
git fetch --prune
git status
```

Alternatively, use `git tifore cleanup <pr-number>` after remote deletion
for verified local cleanup.

Keep the related issue open if additional work or validation is needed.
Move it to Done only when its work is complete.

## Project tracking

The Tifore Development project tracks work through Backlog, Todo,
In Progress, In Review and Done. Pull requests and issues are separate
items, and their statuses may currently require manual updates.

The optional helper creates PR descriptions and inherits milestones. Authorized
maintainers can opt in to Project tracking with `git tifore pr --track` or
`git tifore track-pr <pr-number> --issue <issue-number>`. The issue number
is explicit and a mere reference does not authorize completion. A checked merge
and explicit `--complete` are required for an issue Done update. Review the
[developer helper guide](developer-tools.md) for all safeguards. The labeler
and native Project auto-add remain separate. The optional
[Project lifecycle workflow](project-automation.md) must be enabled by an
administrator. Review [branch rules](branch-protection.md) and
[version branch procedures](releases.md) before changing permanent branches.
