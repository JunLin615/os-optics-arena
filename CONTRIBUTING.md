# Contributing

Work from a branch off current `main`. Explain the user-visible outcome and
include the smallest example that verifies it. Run the following from the root
with Python 3.12 and Git. The foundation check needs no network or credentials. The evaluator tests need the pinned wheels.

```sh
python tools/check.py
git diff --check
python -m pip install --no-deps --require-hashes -r requirements/runtime-py312-linux-x86_64.txt -r requirements/test-py312.txt
python -m pytest
```

On a pull request CI runs the checks that the changed paths need on the pinned stack; `ci-gate` reports the result
([CI selection and budgets](docs/ci.md)). Every push to `main`, a daily run and any manual run also run the checks on
the latest `main` of os-optics, os-optics-kit and os-optics-lens (`python tools/install_sibling_main.py`, see
[tracking sibling main](docs/architecture.md#tracking-sibling-main)); a pull request runs them itself only when it
changes CI, the pinned stack or that installer, and you can start the workflow manually on a branch to run them
before merging. An Arena change must pass on the pinned stack, and must not break sibling main. If `sibling-main`
fails on Arena's own `main` (an upstream change, not this PR), record the gap in the roadmap's dependency gaps or an
issue; it then does not block unrelated PRs, and the gap is fixed in its own PR.

The foundation check covers repository contracts. Each new executable feature
must add its own behavior tests to CI. Keep test inputs redistributable,
deterministic and small. Never commit credentials or local run directories.

Use the development PR template. Autonomous maintainers follow the
[isolated review procedure](AGENTS.md). Apply the
[merge criteria](AGENTS.md#what-blocks-a-merge) to distinguish demonstrated
defects from optional improvements. Outside contributors may submit a PR
without their own review agent. The maintainer handling the merge is responsible
for obtaining the review. New contributions use the [MIT License](LICENSE).
Preserve applicable copyright and permission notices.
