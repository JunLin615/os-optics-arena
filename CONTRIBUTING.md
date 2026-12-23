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

CI also runs the checks on the latest `main` of os-optics, os-optics-kit and os-optics-lens
(`python tools/install_sibling_main.py`, see [tracking sibling main](docs/architecture.md#tracking-sibling-main)).
An Arena change must pass on both the pinned stack and sibling main. If `sibling-main` also fails on Arena's own
`main` (an upstream change, not this PR), record the gap in the roadmap's dependency gaps or an issue; it then does
not block unrelated PRs, and the gap is fixed in its own PR.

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
