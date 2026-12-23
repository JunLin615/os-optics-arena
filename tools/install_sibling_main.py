"""Install the OS packages from the current ``main`` of their GitHub repositories (development tracking only).

    python tools/install_sibling_main.py                      # resolve each main branch, then pip install it
    python tools/install_sibling_main.py --resolve-only       # print the commits without installing
    python tools/install_sibling_main.py --commit os-optics=SHA   # pin one package to a given commit

Arena's development baseline stays the hashed lock in ``versions.lock.json`` and
``requirements/runtime-py312-linux-x86_64.txt``. This tool serves the second CI track, which checks that OS Eval also
works on the sibling repositories' latest ``main`` between releases. It installs the third-party runtime first (run
the hashed runtime lock without its three OS lines, see ``third_party_requirements``), then each OS package in
``versions.lock.json`` with ``--no-deps`` from one resolved commit, so every run records exactly what it tested. It
never edits a lock: versions are locked against each other only at a joint release.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWNER = "JunLin615"
BRANCH = "main"
RUNTIME_LOCK = ROOT / "requirements" / "runtime-py312-linux-x86_64.txt"
TEST_LOCK = ROOT / "requirements" / "test-py312.txt"


def packages() -> list[str]:
    """The OS packages of the development baseline, in lock order."""
    return list(json.loads((ROOT / "versions.lock.json").read_text(encoding="utf-8"))["packages"])


def repository(name: str) -> str:
    return f"https://github.com/{OWNER}/{name}"


def is_commit(text: str) -> bool:
    return re.fullmatch(r"[0-9a-f]{40}", text) is not None


def resolve(name: str, branch: str = BRANCH) -> str:
    """The commit that ``branch`` of the package's repository names now (needs Git and network access)."""
    listed = subprocess.run(["git", "ls-remote", repository(name), f"refs/heads/{branch}"], check=True,
                            capture_output=True, text=True).stdout.split()
    if len(listed) != 2 or not is_commit(listed[0]):
        raise SystemExit(f"cannot resolve branch {branch!r} of {repository(name)}")
    return listed[0]


def third_party_requirements() -> str:
    """The hashed runtime lock without the OS packages, which come from Git instead."""
    names = set(packages())
    kept = [line for line in RUNTIME_LOCK.read_text(encoding="utf-8").splitlines()
            if line.partition("==")[0].strip() not in names]
    return "\n".join(kept) + "\n"


def install(commits: dict[str, str]) -> None:
    with tempfile.TemporaryDirectory(prefix="arena-sibling-") as tmp:
        third_party = Path(tmp) / "third-party.txt"
        third_party.write_text(third_party_requirements(), encoding="utf-8")
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "--require-hashes",
                        "-r", str(third_party), "-r", str(TEST_LOCK)], check=True)
    specs = [f"{name} @ git+{repository(name)}@{commit}" for name, commit in commits.items()]
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", *specs], check=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--resolve-only", action="store_true", help="print the resolved commits and stop")
    parser.add_argument("--commit", action="append", default=[], metavar="NAME=SHA",
                        help="use this full commit for one package instead of its current main")
    args = parser.parse_args(argv)
    names = packages()
    overrides = {}
    for item in args.commit:
        name, _, commit = item.partition("=")
        if name not in names or not is_commit(commit):
            parser.error(f"--commit takes NAME=40-hex-SHA with NAME in {names}, got {item!r}")
        overrides[name] = commit
    commits = {name: overrides.get(name) or resolve(name) for name in names}
    record = {"branch": BRANCH, "commits": commits}
    print(json.dumps(record, indent=1, sort_keys=True))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("### Sibling main under test\n\n| Package | Commit |\n| --- | --- |\n")
            out.writelines(f"| {name} | [`{commit[:12]}`]({repository(name)}/commit/{commit}) |\n"
                           for name, commit in commits.items())
    if not args.resolve_only:
        install(commits)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
