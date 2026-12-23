# Contributing to ShipFactory

1. Open an issue or pick an existing open one before creating the PR. For larger changes, agree on the scope and acceptance criteria in the issue before starting.
2. Fork the repository if you lack push access, then clone your fork. Maintainers can clone the upstream repository directly.
3. Create a topic branch from the current upstream `develop`, for example `feat/123-short-name` or `fix/123-short-name`.
4. Run `./scripts/setup` once per clone to enable the Git hooks. Use Git Bash or WSL on Windows. The hooks flag whitespace and local credential or run-artifact paths, check commit subjects, and reject pushes to `develop` and `main`. If you have existing hooks, run `./scripts/check` manually or integrate the checks into your hook setup.
5. Make the change and run `./scripts/check`. Use [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/) subjects such as `feat(cli): add demo mode`.
6. Push your topic branch and open a pull request against upstream `develop`. Keep `## Linked issue` at the top of the PR description and put `Closes #123` below it. Use `Refs #123` if the issue should remain open after merge. Complete all five sections in the [PR template](.github/PULL_REQUEST_TEMPLATE_GUIDE.md), including test results and relevant evidence.
7. Request review when ready. Update the branch if required, resolve review threads, and squash merge after @PriyanshShrivastava approves the latest commit and the required checks pass. The sole admin can merge their own PRs without an issue or second reviewer after checks pass.

Follow the [code of conduct](CODE_OF_CONDUCT.md) and use the [private reporting process](SECURITY.md) for vulnerabilities.

## Branch names

Use `type/short-kebab-case-description`. An issue number at the start of the description is optional. The description uses lowercase letters, digits and single hyphens. Prefixes are case-sensitive. These are ShipFactory conventions.

| Kind of work | Prefixes | Example |
| --- | --- | --- |
| Feature | `feat`, `feature` | `feat/123-export-csv` |
| Refactoring | `refact`, `refactor` | `refact/parse-options` |
| Documentation | `docs` | `docs/first-run` |
| Bug | `bugFix`, `bugfix`, `fix`, `hotfix` | `bugFix/empty-input` |
| Maintenance | `test`, `chore`, `ci`, `build`, `perf`, `style` | `test/cli-errors` |
| Release or rollback | `release`, `revert` | `release/0-2-0` |

Use `fix:` for bug fix commits and `refactor:` for refactoring commits. Dependabot keeps its generated branch names. See the [PR guide](.github/PULL_REQUEST_TEMPLATE_GUIDE.md) for issue formatting and check failures.

## Branch and PR wording

Use a task-based branch such as `feat/123-export-csv`. Keep assistant names out of branch names, PR titles, descriptions, comments and commit messages. Describe the change and verification directly. Use the contributor's configured Git identity and omit automated attribution trailers.

## Start a topic branch

In a fork, set `upstream` to the ShipFactory repository. For a direct clone use `origin` in its place.

```sh
git fetch upstream develop
git switch -c feat/123-export-csv upstream/develop --no-track
git push -u origin feat/123-export-csv
gh pr create --repo PriyanshShrivastava/shipFactory --base develop
```

If develop advances during review, fetch and merge `upstream/develop` into your topic branch, then push again. CI checks ancestry and the owner approves the updated commit. If you accidentally targeted main, open a new PR against develop using the same branch.

## PR evidence

Review the seven-day Actions artifacts for CLI output, tests and rendered changes. Keep screenshots synthetic. The optional advisory review uses a maintainer-provided Actions secret, one bounded model request and a repository disable switch. See [setup, privacy, limits and local reproduction](docs/pr-evidence.md).
