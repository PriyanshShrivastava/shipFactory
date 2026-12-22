# ShipFactory in Claude Code

Read [the project guide](AGENTS.md) for the source layout, verification commands and contributor policy. Use Python 3.10+, Git and Bash. The planning worksheet and examples work offline.

## Local plugin

Launch `claude --plugin-dir "$PWD/plugins/shipfactory"` from this clone. To work on another checkout, start Claude there with the absolute path to this plugin directory.

- `/shipfactory:plan Add an export option` should produce scope, assumptions, acceptance criteria, a reviewable first slice and a verification plan. Stop at plan approval when the request is for planning.
- `/shipfactory:review` should inspect the current checkout in place. Scope the request to a diff when the user names a PR. Follow the packaged skill directly, avoid recursive CLI calls and return evidence with file and line references.

## Editing the plugin

Keep each skill self-contained under its own directory. The installed plugin can live outside the source repository. Update the shared resource and both manifests when changing the packaged experience. Check the result with `claude plugin validate plugins/shipfactory` and `./scripts/check`. Report any provider checks you skipped.

## Branch and PR wording

Use a task-based branch such as `feat/123-export-csv`. Keep assistant names out of branch names, PR titles, descriptions, comments and commit messages. Describe the change and verification directly. Use the contributor's configured Git identity and omit automated attribution trailers.
