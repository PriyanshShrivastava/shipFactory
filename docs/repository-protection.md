# Maintaining the default branch

The current personal repository has one administrator, @PriyanshShrivastava. The policy uses the repository owner login and the PR author. It ignores who triggered the workflow. Revisit this identity model before adding admins or transferring the repository.

## Two GitHub rulesets

Import both JSON files under **Settings → Rules → Rulesets** on a fresh repository. Verify the workflow job names and check source before activation. Editing the JSON alone does not change live GitHub settings.

- [Protect default branch](../.github/default-branch-ruleset.json) always requires a PR, resolved threads, an up-to-date branch, and passing **Repository checks** and **Linked issue** jobs from GitHub Actions. It blocks deletion and force pushes. Nobody can bypass this ruleset.
- [Maintainer review](../.github/review-ruleset.json) requires one code owner approval and dismisses stale reviews. The admin has a PR-only bypass here. GitHub applies this exception to the merging actor across PRs. The mandatory **Linked issue** job separately verifies the author's eligibility and requires the owner's approval on the current commit for other authors.

## Merge procedure

For your own PR, mark it ready, wait for both checks and resolve conversations. Use the review bypass in the squash merge dialog if prompted. For contributor PRs, check the linked issue, inspect the changes and approve the current revision. Review events rerun the policy. Verify the issue is still open before merging. Issue state is sampled at check time. Closing an issue alone does not trigger the workflow.

Keep Actions tokens read-only. Review workflow and policy edits before approving fork runs. Enable squash merging, automatic merged-branch deletion, private vulnerability reporting, secret scanning and push protection. Keep CODEOWNERS and the disclosure URL current.

Inspect live rules with `gh api repos/{owner}/{repo}/rules/branches/main`. If you rename main, update workflow filters and the push hook. See [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository).
