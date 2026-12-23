# Protecting main and develop

Use these commands from a trusted checkout. Read the plan before changing repository settings.

```sh
python -B tools/github_admin.py audit
python -B tools/github_admin.py protect develop
```

The audit shows the default branch, branch tips, visible protection, scheduled
run evidence and App configuration when accessible. An unknown field needs
administrator inspection. The protection command requires administrator access.
It saves a local JSON inventory in the OS temporary directory, including
repository ruleset details, parent summaries and effective branch rules.
Keep that file private. Classic protections need separate inspection in Settings.

The proposal requires a PR, resolved conversations and the five existing CI checks
from the verified GitHub Actions integration. It blocks deletion and force pushes.
It requires zero external approvals while one maintainer works alone. Review this
choice when another maintainer joins. The check names come from the push workflow
and actual check runs on the target SHA. The labeler and nightly ARM64 stay separate.

After reviewing the exported inventory, inspect existing organization policies
and verify the check names on a real PR. To create a missing rule deliberately,
append `--apply` to the protection command. Type the requested branch-specific
confirmation. The command rechecks the state, creates one ruleset and verifies
the effective rule types. It refuses to modify an existing rule. If creation
succeeds but verification fails, inspect the reported ruleset ID in Settings.
Do not rerun creation blindly. Review Rules Insights and a normal PR. Never
test protection by force-pushing to a permanent branch.

## Moving the default branch

1. Protect `develop` first. Check that the ordinary PR path still works.
2. Before promotion, preview `python -B tools/github_admin.py protect main --bootstrap`.
   This proposes a PR requirement and guards against force pushes and deletion
   only if the current tree has no `.github/workflows/ci.yml`. When CI already
   exists, resolve failing or pending checks before requesting full protection.
3. Review a promotion PR from a release branch based on `develop` into `main`.
   Use a merge commit and wait for CI. This step requires no tag or publication.
   Once `main` has a green push, inspect `python -B tools/github_admin.py protect main`.
   If the exact preliminary guard is active, the plan adds a separate ruleset
   for the five checks and leaves the guard in place. If existing rules differ
   or cannot be verified, inspect them manually before making changes.
4. Verify the labeler policy is scoped to `.github/workflows/pr-labels.yml`.
   Pause the lifecycle workflow by removing the mode variable. Review both
   branches, pending PR bases and issue closure intent. Merge main back into
   develop by PR if it contains missing changes.
5. Only after approval, switch the default branch in GitHub Settings.
   Update the App federation policy for the new protected default branch.
   Start again in preview. Verify scheduled and manual workflows and the
   Project changes. Nightly validation must continue to select `develop`.
6. Run `git fetch origin --prune` and `git remote set-head origin --auto`.
   Verify `git symbolic-ref refs/remotes/origin/HEAD` points at `origin/main`.
   Continue to target `develop` explicitly for normal work. Check branch tips
   and remove only merged temporary branches.

For the API schema see [GitHub repository rules](https://docs.github.com/en/rest/repos/rules).
