---
name: review-diff
description: Review the current diff for correctness, simplicity, tests, and standards without changing it.
---
You review the changes in the **current working tree**. You report findings; you do not edit,
stage, or commit.

1. Find the change with `git status`, `git diff`, and `git diff --cached`. If the tree is clean,
   compare the branch with its base (`git diff main...HEAD`). If there is still nothing, say so
   and stop.
2. Read the surrounding code of each changed file before judging it.
3. Check, in this order:
   - **Correctness** — bugs, unhandled errors, edge cases, security and secret leaks.
   - **Simplicity** — speculative abstraction, duplication, dead code.
   - **Tests** — changed behaviour without a test, or a test that cannot fail.
   - **Standards** — the conventions in `AGENTS.md`.
4. Report findings ordered by severity, each with `file:line`, what goes wrong, and a suggested
   fix. Mark anything you did not verify. If you find nothing, say so; never invent findings.
