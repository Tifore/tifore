# Project automation

The optional workflow reconciles existing, unarchived cards in Tifore Development
(Project 1). Keep native auto-add enabled. New work starts in Backlog. Configure
native Item closed for issues only if available, so closing an unmerged PR does
not finish it. Native PR merged can move a card earlier than the CI policy.
Disable that overlap if the verified transition should be authoritative.

| Input | Action after reconciliation |
| --- | --- |
| Open, ready or reopened PR | In Review |
| Draft or latest review requests changes | In Progress |
| Closed without merge | Preserve |
| Merged into main or develop | Done only after five successful push checks at the merge SHA |
| Existing issue explicitly selected by a maintainer | Follow an open same-repository PR with an exact reference |
| Merged with explicit completion | Move that open issue to Done if verified, which may close it |

A scheduled run at minutes 13 and 43 considers PR cards only. New cards may
take time to appear. A fork may have a PR card but cannot select an issue.
A PR body alone never grants authorization. A reference (`Refs #12` or `Closes #12`
on its own line) is a consistency check. It does not create a native Development
link. Use the Development sidebar if that relationship is needed. The GitHub
closing-keyword mechanism can operate independently on the default branch.
Copying a milestone requires explicit `inherit` on an open PR, a selected issue
with an open milestone and no existing PR milestone.

## Safe activation by an organization owner

1. Merge the reviewed workflow and complete [branch protection](branch-protection.md).
   Inspect the existing **Tifore Project Automation** App before creating anything.
   Run `git tifore audit`. If GitHub omits an installation's client ID, the audit
   tries to match the slug, App ID and owner before comparing the client ID.
   An inconclusive result requires inspection of the existing App. Check the
   client ID against the App settings. The numeric installation ID and the
   numeric App ID serve different purposes. Check private visibility and
   limit installation to Tifore/tifore.
   The App needs read access to metadata, pull requests and issues, and write access
   to organization Projects. The registration also requests Checks read.
   The CI read and optional milestone update use the
   repository token. Do not grant the App repository contents write access.
2. Follow GitHub's [workload federation instructions](https://docs.github.com/en/enterprise-cloud@latest/apps/creating-github-apps/registering-a-github-app/creating-a-workload-federation-policy-for-a-github-app).
   Allow only Tifore/tifore, `.github/workflows/pr-lifecycle.yml`, the protected
   default branch and the `workflow_dispatch` and `schedule` events. If federation
   is unavailable, leave the workflow disabled and use `git tifore track-pr`.
3. Set the repository Actions variable `TIFORE_PROJECT_APP_CLIENT_ID` to the existing
   App client ID. No private key belongs in the clone. Set `TIFORE_PROJECT_MODE`
   to `preview`. A missing mode or client ID skips the job. A skipped job proves nothing.
4. In Actions, run **Project lifecycle** on the protected default branch with
   one real PR number and all switches off. Compare its preview with the board.
   Then try its related issue number if the author added the reference. Verify
   no cards were written. Test a draft, ready PR, missing issue and unmerged close.
5. After review only, `apply` mode enables scheduled PR writes immediately.
   Manual writes also require the `apply` input. Keep `complete` off until
   the whole issue is finished. A second run should report no changes.
   Remove the mode variable to stop future writes and cancel in-flight jobs.

The job checks out its trusted workflow commit with credentials disabled. It never
checks out PR heads or executes their text. Permissions for OIDC and milestone
writes apply to this job. Preview relies on the script's no-write path, so the
workflow and supporting scripts must receive the same review as other privileged
code. Re-reading before each change reduces concurrent updates. The API offers
no multi-card transaction. If a request fails, inspect the current board and
preview again. Archived, missing or ambiguous cards require manual attention.
The script stops on incomplete review history rather than guessing.
