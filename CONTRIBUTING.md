# Contributing

Work from a branch off current `main`. Explain the user-visible outcome and
include the smallest example that verifies it. Run the following from the root
with Python 3.12 and Git. The initial checks need no network or credentials.

```sh
python tools/check.py
git diff --check
```

The foundation check covers repository contracts. Each new executable feature
must add its own behavior tests to CI. Keep test inputs redistributable,
deterministic and small. Never commit credentials or local run directories.

Use the development PR template. Autonomous maintainers follow the
[isolated review procedure](AGENTS.md). Outside contributors may submit a PR
without their own review agent. The maintainer handling the merge is responsible
for obtaining the review. New contributions use the [MIT License](LICENSE).
Preserve applicable copyright and permission notices.
