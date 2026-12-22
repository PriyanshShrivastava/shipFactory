# Contributing to ShipFactory

1. Open an issue or pick an existing one. For larger changes, agree on the scope and acceptance criteria in the issue before starting.
2. Fork the repository if you lack push access, then clone your fork. Maintainers can clone the upstream repository directly.
3. Create a topic branch from the current upstream `main`, for example `feat/123-short-name` or `fix/123-short-name`.
4. Run `./scripts/setup` once per clone to enable the Git hooks. Use Git Bash or WSL on Windows. The hooks flag whitespace and local credential or run-artifact paths, check commit subjects, and reject pushes to `main`. If you have existing hooks, run `./scripts/check` manually or integrate the checks into your hook setup.
5. Make the change and run `./scripts/check`. Use [Conventional Commit](https://www.conventionalcommits.org/en/v1.0.0/) subjects such as `feat(cli): add demo mode`.
6. Push your topic branch and open a pull request against upstream `main`. Keep `## Linked issue` at the top of the PR description and put `Closes #123` below it. Use `Refs #123` if the issue should remain open after merge. Include the commands and results you ran, plus screenshots or QA evidence as appropriate.
7. Request review when ready. Update the branch if required, resolve review threads, and squash merge after an eligible reviewer approves and the required checks pass.

Follow the [code of conduct](CODE_OF_CONDUCT.md) and use the [private reporting process](SECURITY.md) for vulnerabilities.
