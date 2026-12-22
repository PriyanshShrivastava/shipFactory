# ShipFactory GitHub review instructions

Start with the linked issue and the PR's acceptance criteria. Expect topic branches to target develop and only admin releases from develop to target main. Check the base and head revisions before reviewing changed lines. Trace changes to CLI commands, plugin resources and CI jobs through their callers. Look for missing error handling, regressions in existing inputs, conflicting documentation, and repeated policy logic.

For workflow changes, verify least-privilege tokens, fork behavior, check names, and the source of the author and reviewer identities. The event sender can differ from the PR author. Check that an owner-authored PR can merge after checks and a contributor PR needs a prior open issue and a current owner approval.

Use the [review skill](../plugins/shipfactory/skills/review/SKILL.md) for a deeper pass. Give evidence, affected behavior and a small regression test for each defect. Label optional cleanup separately. Automated feedback cannot grant a maintainer approval.

## Branch and PR wording

Use a task-based branch such as `feat/123-export-csv`. Keep assistant names out of branch names, PR titles, descriptions, comments and commit messages. Describe the change and verification directly. Use the contributor's configured Git identity and omit automated attribution trailers.
