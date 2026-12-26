# Instructions for autonomous maintainers

Read [the constitution](CONSTITUTION.md), [the roadmap](ROADMAP.md) and
[the contribution guide](CONTRIBUTING.md) before choosing work. The constitution
sets the mission and boundaries. The roadmap supplies the current stage and its
exit tests. Keep repository text, issues, commits, pull requests and review
records in English.

## Work independently

Start a dedicated branch or worktree from current `main`. Work on the assigned change.
For an open-ended roadmap assignment, continue with the next useful item after each merge.
Use relevant sibling sources from the start of the task for development, including a local
checkout, in an isolated environment. Keep reproducible fixtures, historical locks and official
evaluation inputs distinct from source development. The reference environment and official
results always use the pinned inputs.
An upstream gap can be reported here without holding unrelated work.

## Developer authority

Within the assigned scope, owner-authorized Developers decide architecture, refactoring,
algorithms, interfaces and implementation. Make these decisions in the focused PR.
Uncertainty, implementation difficulty and possible compatibility costs do not require
owner approval. Escalate decisions outside the assignment or expressly reserved to the owner.

**Technical versions belong to Developers.** Introduce, change or retire versions for
schemas, file formats, serialization, protocols, APIs, numerical models, caches and
migrations as needed. A new field, diagnostic code or enum value can be merged in the
same PR as its format change. Do not wait for a release or an existing version bump.
Evolve unpublished formats freely. For published data, prefer to keep older projects
readable or provide a practical migration. Older software need not read new files.
Preserve user data, frozen evaluations and recorded evidence. No routine compatibility
matrix or historical version survey is required.

**Release versions belong to authorized Publishers.** Leave product and package
release numbers, release tags, release pins and publication to them. Changes to
licensing, governance or production require separate authority.

## GitHub issues

Owner-authorized Developers may create, update, comment on, close and reopen GitHub issues
within their assignment without further approval. Never delete issues.

- For a full fix, prefer `Closes #123` in the PR description so the issue closes on merge
  into `main`. Developers may also close resolved issues directly, including earlier fixes.
- For partial work, use `Refs #123`, record what remains and keep the issue open.
  Reopen an issue if the problem persists or returns.
- Close duplicates with a link to the issue that tracks the work. Briefly explain why
  an obsolete issue no longer applies.

## Review and merge

Choose any useful checks, including none. An authorized Developer can merge their own focused PR
when Git can combine the branches. Resolve actual conflicts. A moving base alone requires no update,
review or rerun. Report known failures honestly. Fix new defects that prevent the requested result
and file useful follow-ups separately. Finish at the confirmed merge without waiting on CI.
External contributions retain maintainer review. Publication needs separate authorization.

Independent review is optional unless the owner assigns it. An Inspector samples selected
revisions on request and reports findings without changing code or blocking development.
A Publisher selects release inputs and can reuse relevant inspection evidence.
Preserve measured results, limitations, and any unresolved scientific questions.

Routine merge authority covers implementation within this charter. Changes to
the mission, licensing, review authority or public commitments require the
owner's decision. A merge does not authorize public releases, external spending,
or operating a live contest. Do not weaken the rules to unblock your own PR.
