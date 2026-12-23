# Branch and release policy

Set `develop` as the default branch. Enable squash and merge commits in repository settings. The per-branch rules select the merge method. The repository owner is the sole administrator.

## Contributions

Create a topic branch at the latest upstream develop commit. Open a PR to develop. The [default branch rules](../.github/default-branch-ruleset.json) require a squash PR, resolved discussions, current base, **Repository checks** and **Linked issue**. The [review rules](../.github/review-ruleset.json) require code owner approval and dismiss stale reviews. Only admins have a PR-only review bypass. The policy job verifies an earlier open issue and current owner approval for other authors. Issue state is checked when the job runs.

Git records parent commits. CI checks that the develop tip is an ancestor of the proposed head. Branches created at identical commits have indistinguishable origins. Update stale branches before final review.

## Weekly or fortnightly release

The owner reviews the accumulated changes and opens one release PR when ready.

```sh
git fetch origin main develop
git log --oneline origin/main..origin/develop
gh pr create --base main --head develop --title "Release $(date +%F)" --body-file release-notes.md
```

Prepare the release notes with all five sections from the [PR template guide](../.github/PULL_REQUEST_TEMPLATE_GUIDE.md). Review the final diff after the latest push. Resolve discussions and wait for **Repository checks** and **Release source**. Use a merge commit to preserve ancestry across releases. The release check validates the owner and same-repository develop branch. The admin bypass applies only to the update restriction. Keep develop after the merge.

The [admin restriction](../.github/admin-ruleset.json) permits only admins to update main via a PR. The [release rules](../.github/release-ruleset.json) require both checks without bypass and prevent direct pushes, deletion and force pushes. Main can contain a release merge commit absent from develop, so release PRs test the combined tree without requiring that commit on develop.

## Operations

Import all four rule files under Settings → Rules → Rulesets when setting up another repository. Verify live rules with `gh api repos/{owner}/{repo}/rules/branches/main` and the corresponding develop endpoint. Changes to local JSON require separate application on GitHub.

Keep Actions tokens read-only by default. The routing workflow alone needs PR write permission to close invalid main PRs. It reads metadata only. Never run PR code there. Keep private vulnerability reports, secret scanning and push protection enabled. Update CODEOWNERS and owner comparisons if ownership changes.
