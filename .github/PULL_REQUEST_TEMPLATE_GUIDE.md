# Preparing a pull request

Start from upstream develop and choose a topic branch name from the [contributor guide](../CONTRIBUTING.md). GitHub fills in the [template](pull_request_template.md) when you create a PR in the browser. For the CLI, start with `gh pr create --base develop --template .github/pull_request_template.md` or pass a completed description with `--body-file`.

Open an issue first and leave it open during review. Keep the Linked issue heading first and add a single line such as `Closes #123` for a complete fix or `Refs #123` for an incremental PR. The linked issue must predate the PR. If you opened the PR first, create a replacement after filing the issue. The repository owner may omit the issue section.

Fill in these five sections for every PR, including owner-authored changes, dependency bumps and releases.

| Section | What reviewers need |
| --- | --- |
| Problem and expected outcome | The current behavior, who it affects and what should change |
| Changes and scope | Behavior changed, acceptance criteria covered and any related work left open |
| Verification | Commands and results, relevant evidence, and reasons for skipped checks |
| Risks and rollout | Compatibility, migration, configuration and rollback details, as applicable |
| Reviewer notes | A starting file, a trade-off or a scenario worth trying |

For small changes, one concrete sentence per section is enough. Explain inapplicable items. For example, a documentation-only change can say that reverting the commit restores the previous text. Replace HTML prompt comments and placeholder text with your own details.

**Linked issue** checks the contribution description along with branch naming, issue eligibility and maintainer review. **Release source** checks the release description. Keep the release summary and evidence current as develop advances. Editing a description reruns the corresponding check.
