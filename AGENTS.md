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
   Never change another repository, install a local sibling checkout, or chase an
   unmerged upstream branch to get a test passing. Testing the sibling
   repositories' merged GitHub `main` with `tools/install_sibling_main.py`, in
   the `sibling-main` CI job or locally, is allowed: the owner chose that
   development track in December 2026.

## Review every development PR

The implementing agent must spawn a fresh, isolated review subagent with **no
inherited conversation** (for example, `fork_turns="none"`). Give it the
repository, base and head commit IDs, PR scope, acceptance criteria and any
previous blocker list. It should read the governing files itself, inspect the
full diff, test the scientific claims and supported workflows at risk, run
relevant checks and report its verdict. It must not implement
the change or merge it. Review is read-only and does not recursively request
another reviewer.

Record the actual review in the PR description or a PR comment with the full
base and head IDs, checks run, findings, residual risks and an explicit
`APPROVE` or `CHANGES_REQUESTED`. Never invent a review. Resolve blocking
findings and obtain fresh isolated approval for any new head. If the base
moves, update the branch without rewriting shared history and re-review
the new pair before merging.

An authorized implementing agent may merge its own routine development PR
after isolated approval and green required CI on the reviewed revision. Use
`gh pr merge NUMBER --squash --match-head-commit HEAD_SHA` with the actual
values. Do not bypass branch rules or use admin overrides. This review record
is an agent procedure, distinct from a GitHub account approval. When review,
CI or write access is unavailable, leave the PR open and document the blocker.

## What blocks a merge

Spend review time first on optical physics, mathematics, numerical accuracy
and the engineering decision the change supports. Set acceptance criteria
before implementation. Keep explicit contracts and existing guarantees in
scope even if the PR description omits them.

Request changes for a concrete defect introduced or exposed by this change:

- Incorrect physics, math, units, convergence, validity or reproducibility
  that can change a supported result or a decision within the declared scope.
- A failed acceptance criterion, regression in a supported workflow, false
  success, data loss, material security or privacy risk, or licensing violation.
- A failing required check or a missing mandatory verification. A queued
  check only delays merging.

Examples include a valid stop geometry giving the wrong pupil, an invalid
MTF treated as measured, a unit error in the cost model or a changed rank
under a frozen scoring recipe. A rare lens layout is still in scope when
the declared optical model supports it.

For each blocker give the affected requirement, a minimal reproduction or
specific code or mathematical evidence, expected and actual behavior, and
the consequence. Report all known blockers together. Keep speculative edge
cases, optional hardening, cosmetic issues and out-of-scope enhancements in
a short follow-up list. Use a GitHub issue for actionable deferred work.
If only follow-ups remain, return `APPROVE` and proceed once CI is green.
Do not require a cleanup commit or another review for those items.

On later rounds focus testing on earlier blockers, the latest changes and
regressions. Reopen a settled point only with new evidence. After two
change requests, summarize unresolved blockers and the smallest passing
test for each before further work. Do not expand the scope to adjacent
hypotheticals. A newly demonstrated blocker still requires correction
regardless of the round count. Never approve merely because time elapsed.

## Stage boundaries

Only at a roadmap checkpoint, request a separate independent stage reviewer
outside the implementing agent's work loop. Supply the stage range, goals,
evidence and reproduction commands. The reviewer audits the integrated result
against the mission, checks for drift, reproduces acceptance tests and identifies
corrections. Apply the same impact criteria to the full stage, including
all roadmap exit tests. Record a durable report under `docs/reviews/` with scope, evidence,
verdict and required fixes. Close blocking findings through normal PRs and
obtain independent re-verification before advancing. Keep working on corrections
or other ready work within the current stage while waiting.

Routine merge authority covers implementation within this charter. Changes to
the mission, licensing, review authority or public commitments require the
owner's decision. A merge does not authorize public releases, external spending,
or operating a live contest. Do not weaken the rules to unblock your own PR.
