# Contributing

Work from a branch off current `main`. Explain the user-visible outcome and
include the smallest example that verifies it. Select from these examples from the root
with Python 3.12 and Git. The foundation check needs no network or credentials. The evaluator tests need the pinned wheels.

```sh
python tools/check.py
git diff --check
python -m pip install --no-deps --require-hashes -r requirements/runtime-py312-linux-x86_64.txt -r requirements/test-py312.txt
python -m pytest
```

Request a run in Actions by choosing a workflow and the branch to check. For example,
`gh workflow run ci.yml --ref my-branch` checks that ref once the workflow is available on
the default branch. The result is advisory. Use heavy suites for owner-requested inspections
and release qualification. Reuse relevant evidence and run focused examples locally as needed.

The [CI guide](docs/ci.md) describes the reference stack and the sibling-source comparison. Keep test inputs small, deterministic and redistributable. Keep credentials and local runs private.

The sibling installer can stop at `pip check` before any tests run. Compare the
same step and error on the upstream snapshot to help isolate the cause. Record
which paths remain untested. After a fix, request `sibling-main` on the affected
revision if needed. There is no need to replay intervening PRs.

## Pull requests

Choose any useful checks, including none. An authorized Developer can merge their own focused PR
when Git can combine the branches. Resolve actual conflicts. A moving base alone requires no update,
review or rerun. Report known failures honestly. Fix new defects that prevent the requested result
and file useful follow-ups separately. Finish at the confirmed merge without waiting on CI.
External contributions retain maintainer review. Publication needs separate authorization.

Owner-authorized Developers can [decide architecture and technical versions](AGENTS.md#developer-authority)
and [manage issues within their assignment](AGENTS.md#github-issues) without further approval.
Release numbering and publication require separate authorization.

New contributions use the [MIT License](LICENSE). Preserve applicable copyright and permission notices.
