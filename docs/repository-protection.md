# Repository protections

Use the [branch ruleset](../.github/default-branch-ruleset.json) for the default branch. It requires a pull request, one eligible approving review, fresh review after changes, resolved review threads, a current base branch, and successful GitHub Actions checks named `Repository checks` and `Linked issue`. It restricts merges to squash and blocks force pushes and branch deletion.

## Configure a fresh GitHub repository

1. Enable GitHub Issues and Actions. Open a starter PR and run both checks before requiring them. The check names must match the job names in the workflows.
2. In **Settings → Rules → Rulesets**, import `.github/default-branch-ruleset.json`. Inspect the rules and required check sources, then activate it. The target follows the repository's default branch. For a renamed default branch, update the workflow triggers and local push hook to match. [GitHub ruleset documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/managing-rulesets-for-a-repository)
3. In **Settings → General → Pull Requests**, enable squash merging and automatic deletion of merged branches. Leave the merge queue disabled with these workflows.
4. In **Settings → Advanced Security**, enable private vulnerability reporting, secret scanning, and push protection. Update the private reporting link and CODEOWNERS when reusing the starter in another repository.
5. For an owner-authored PR, an additional collaborator with write access or higher must review. Confirm that reviewer access is in place before asking the author to merge.

First-time fork contributors may need a maintainer to approve their workflow run. Review changes to workflows, scripts, or rule configuration before approving a run or PR. For Dependabot PRs, add the linked issue to the PR description or bring the update into an issue-linked contributor PR.

To check which rules actually apply, use **Settings → Rules → Rulesets** or `gh api repos/{owner}/{repo}/rules/branches/main`. Test on a PR and inspect the merge box for unmet requirements.
