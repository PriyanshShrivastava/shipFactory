# Preparing a pull request

Open an issue first and leave it open during review. Branch from upstream `develop` and target `develop` and use a name from [the contributor guide](../CONTRIBUTING.md). Keep the opening heading in the PR template and replace the placeholder with a single line.

```md
## Linked issue

Closes #123
```

Use `Refs #123` for incremental work. The check reads the description and verifies the number in this repository. The issue must predate the PR. If you opened the PR first, open an issue and create a replacement PR using the same commits. The sole admin can omit the issue section on their own PRs.

Explain the problem and observable result. Include commands with outcomes, relevant screenshots, skipped checks and any migration or rollback notes. When asking for review, call out unclear tradeoffs.

The **Linked issue** job also checks branch naming and maintainer review. A pending approval can leave the job red until the owner reviews. A new push requires fresh approval. Reopen a mistakenly closed issue and rerun the check. Reviewers should keep the issue open through merge.
