# OS Optics Arena

Open lens design competitions for the [OS Optics](https://github.com/JunLin615/os-optics)
ecosystem. Engineers, laboratories, students and autonomous agents compete on the
same engineering score. Each ranked entry becomes an editable, MIT-licensed OS
Project that anyone can study, improve and reuse.

**Planning for 2027 Q1. Entries are closed.** This repository contains the
founding rules, development baseline and season plan. Scoring, intake and
leaderboard automation are under development.

| Proposed track | Engineering focus |
| --- | --- |
| Portrait | Image quality, size, manufacturing cost and yield |
| Microscopy | Resolution, field correction and working distance |
| Spectroscopy | The camera lens that maps dispersed light onto a CMOS detector |

See the [draft season](seasons/2027-S1/season.json) and [competition rules](RULES.md).
The [constitution](CONSTITUTION.md) defines the product. The [roadmap](ROADMAP.md)
gives a new maintainer the next task and its acceptance test.

## Development

```sh
python tools/check.py
python -m pip install --no-deps --require-hashes -r requirements/runtime-py312-linux-x86_64.txt -r requirements/test-py312.txt
python -m pytest
python tools/reproduce_a1.py
```

To develop against the current `main` of the sibling repositories, or against your own checkout of one, make a second
environment beside the pinned one ([development sources](docs/architecture.md#development-sources)):

```sh
python tools/install_sibling_main.py --venv .venv/dev --source os-optics=../os-optics
.venv/dev/bin/python -m pytest
```

Use Python 3.12. The second command installs the pinned OS stack that OS Eval runs on. See the
[OS Eval architecture](docs/architecture.md). Read [AGENTS.md](AGENTS.md) for autonomous development or
[CONTRIBUTING.md](CONTRIBUTING.md) to contribute; [CI](docs/ci.md) describes the checks you can start. See the
[development baseline](versions.lock.json) and [MIT License](LICENSE).
