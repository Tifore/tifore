# Pull requests

Open a pull request from your fork to `Tifore/tifore` on `develop`.
Describe the change, how to test it and any remaining limitations.
Reference an issue with `Refs #42` on its own line when appropriate.

## Plain Git

If `origin` is your fork, add the official repository once as `upstream`
if it is not already configured. Confirm the remotes with `git remote -v`.

```sh
git remote add upstream https://github.com/Tifore/tifore.git
git fetch upstream develop
git switch --no-track -c docs/clarify-setup upstream/develop
```

After editing, review and stage your changes, then commit and publish the topic.

```sh
git diff --cached --check
git commit -m "docs: clarify setup"
git push -u origin docs/clarify-setup
```

Open the PR on GitHub, selecting your fork as the source. You can also use
[Git Tifore](developer-tools.md) to submit the PR. For organization-owned forks,
use the web interface. Push follow-up commits to the same topic. Check
[CI](continuous-integration.md), respond to feedback and let the review finish.
