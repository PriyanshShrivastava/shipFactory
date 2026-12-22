# Delivery plan

## Problem and scope

- Business analyst and product manager: identify the user, their problem, the intended outcome, and what is in and out of scope.
- Record assumptions and unresolved decisions.
- Write acceptance criteria as observable outcomes.

## Approach and first slice

- Architect and designer: name affected components, user flows, and key tradeoffs. Include accessibility and migration needs where relevant.
- Scrum master: order the work, identify dependencies, and choose the first independently reviewable slice.
- **Human approval** of the plan before implementation.

## Implementation and verification

- Developer: link the issue and identify the topic branch or worktree. List the concrete implementation steps.
- QA: map each acceptance criterion to a test, expected result, and evidence to attach to the PR.
- Reviewer: document residual risks, compatibility, and rollback. Record blocked or skipped checks.
- **Human approval** of the PR before merge, with CI passing and review threads resolved.

## Release handoff

- Release manager: capture release notes, rollout steps, and how to verify or roll back the change.
- **Human approval** before deployment.
