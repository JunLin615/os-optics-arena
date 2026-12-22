# Instructions for autonomous maintainers

Read [the constitution](CONSTITUTION.md), [the roadmap](ROADMAP.md) and
[the contribution guide](CONTRIBUTING.md) before choosing work. The constitution
sets the mission and boundaries. The roadmap supplies the current stage and its
exit tests. Keep repository text, issues, commits, pull requests and review
records in English.

## Work independently

1. Check the current branch, open pull requests and stage evidence. Continue the
   earliest unfinished item that is ready. Work on one reviewable change at a
   time in a dedicated branch or worktree. Leave unrelated edits alone.
2. State an observable acceptance test. Run it, include a failing or boundary
   case when behavior changes, and run the repository checks. Update the relevant
   docs and the roadmap when a deliverable lands.
3. Open a development PR. Follow the review procedure below. After merging,
   verify main and continue to the next ready item without waiting for routine
   approval. At handoff record the last merged PR, test evidence, blockers and
   next action in the PR or roadmap. Avoid recurring status-only commits.
4. If an upstream feature is missing, document a minimal reproducer and the
   affected capability locally. Continue independent work. Stay in this repository.
   Never change another repository, install a sibling checkout, or chase an
   upstream branch to get a test passing.

## Review every development PR

The implementing agent must spawn a fresh, isolated review subagent with **no
inherited conversation** (for example, `fork_turns="none"`). Give it the
repository, base and head commit IDs, PR scope and acceptance criteria. It
should read the governing files itself, inspect the full diff, try to disprove
the change, run relevant checks and report its verdict. It must not implement
the change or merge it. Review is read-only and does not recursively request
another reviewer.

Record the actual review in the PR description or a PR comment with the full
base and head IDs, checks run, findings, residual risks and an explicit
`APPROVE` or `CHANGES_REQUESTED`. Never invent a review. Resolve blocking
findings and obtain fresh isolated approval for any new head. Rebase and
re-review if the reviewed base has moved before merging.

An authorized implementing agent may merge its own routine development PR
after isolated approval and green required CI on the reviewed revision. Use
`gh pr merge NUMBER --squash --match-head-commit HEAD_SHA` with the actual
values. Do not bypass branch rules or use admin overrides. This review record
is an agent procedure, distinct from a GitHub account approval. When review,
CI or write access is unavailable, leave the PR open and document the blocker.

## Stage boundaries

Only at a roadmap checkpoint, request a separate independent stage reviewer
outside the implementing agent's work loop. Supply the stage range, goals,
evidence and reproduction commands. The reviewer audits the integrated result
against the mission, checks for drift, reproduces acceptance tests and identifies
corrections. Record a durable report under `docs/reviews/` with scope, evidence,
verdict and required fixes. Close blocking findings through normal PRs and
obtain independent re-verification before advancing. Keep working on corrections
or other ready work within the current stage while waiting.

Routine merge authority covers implementation within this charter. Changes to
the mission, licensing, review authority or public commitments require the
owner's decision. A merge does not authorize public releases, external spending,
or operating a live contest. Do not weaken the rules to unblock your own PR.
