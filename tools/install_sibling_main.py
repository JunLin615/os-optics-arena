"""Install the OS packages from the current ``main`` of their GitHub repositories (development tracking only).

    python tools/install_sibling_main.py                      # resolve each main branch, then pip install it
    python tools/install_sibling_main.py --resolve-only       # print the commits without installing
    python tools/install_sibling_main.py --commit os-optics=SHA   # pin one package to a given commit
    python tools/install_sibling_main.py --venv DIR           # install into a development environment of its own
    python tools/install_sibling_main.py --venv DIR --source os-optics=../os-optics   # a local checkout, edits included
    python tools/install_sibling_main.py --venv DIR --sources FILE    # exactly the commits and wheels a file names

Arena's development baseline stays the hashed lock in ``versions.lock.json`` and
``requirements/runtime-py312-linux-x86_64.txt``. This tool serves the second CI track, which checks that OS Eval also
works on the sibling repositories' latest ``main`` between releases. It installs the third-party runtime first (run
the hashed runtime lock without its three OS lines, see ``third_party_requirements``), then each OS package in
``versions.lock.json`` with ``--no-deps`` from one resolved commit, so every run records exactly what it tested, and
finally runs ``pip check`` so that a new or tighter requirement on sibling main fails here rather than in a test
(documented dependency gaps excepted, see ``KNOWN_GAPS``). It never edits a lock: versions are locked against each other only at a joint release.

``--sources FILE`` reads JSON with ``commits`` (a full commit, or an object with ``commit``, ``repo`` and, for a local
checkout, ``path``, ``tree`` and ``local_edits``) and optionally ``builds`` (``commit``, ``version``, ``sha256`` and the
``path`` of a wheel), both keyed by package. A named wheel is verified and installed; a package the file lacks is an
error. ``--venv`` makes a disposable environment, replaced on each run, and leaves the record of what it holds in
``arena-dev-sources.json`` there. Without it the tool installs into the running interpreter, but never over the exact
packages of the reference lock unless ``--replace-reference`` says so.
"""

from __future__ import annotations

import argparse
import hashlib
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
ENVIRONMENT_RECORD = "arena-dev-sources.json"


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


def git(path, *args, env=None) -> str:
    base = {key: value for key, value in os.environ.items() if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    run = subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, env=base | (env or {}))
    if run.returncode:
        raise SystemExit(f"git {args[0]} failed in {path}: {run.stderr.strip()}")
    return run.stdout.strip()


def checkout(path, export: Path | None = None) -> dict:
    """The commit of a local checkout and its local edits (untracked files included, ignored ones not).

    The files are staged in a temporary index and object folder, so the checkout itself is not touched. ``export``
    receives exactly the files that ``tree`` identifies.
    """
    path = Path(git(Path(path).expanduser(), "rev-parse", "--show-toplevel"))
    entry = {"commit": git(path, "rev-parse", "HEAD"), "from": "checkout", "path": str(path)}
    with tempfile.TemporaryDirectory(prefix="arena-index-") as tmp:
        (Path(tmp) / "objects").mkdir()
        objects = git(path, "rev-parse", "--path-format=absolute", "--git-path", "objects")
        env = {"GIT_INDEX_FILE": f"{tmp}/index", "GIT_OBJECT_DIRECTORY": f"{tmp}/objects",
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
        git(path, "read-tree", "HEAD", env=env)
        git(path, "add", "--all", env=env)
        tree = git(path, "write-tree", env=env)
        edits = git(path, "diff", "--name-only", "--no-renames", "-z", "HEAD", tree, env=env)
        if edits:
            entry |= {"tree": tree, "local_edits": edits.strip("\0").split("\0")}
        if export:
            git(path, "checkout-index", "--all", f"--prefix={export}/", env=env)
    return entry


def file_sha256(path) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError as error:
        raise SystemExit(f"cannot read the wheel {path}: {error.strerror}") from None


def read_sources(file, names) -> dict[str, dict]:
    """The commit, checkout or verified wheel that a sources file selects for each of ``names``."""
    try:
        data = json.loads(Path(file).read_text(encoding="utf-8"))
        commits, builds = data.get("commits") or {}, data.get("builds") or {}
        selected = {}
        for name in names:
            entry, build = commits.get(name) or {}, builds.get(name) or {}
            entry = {"commit": entry} if isinstance(entry, str) else dict(entry)
            if build.get("path"):
                if entry and entry.get("commit") != build.get("commit"):
                    raise SystemExit(f"{file}: the {name} wheel was built from {build.get('commit')}, "
                                     f"but the selected commit is {entry.get('commit')}")
                keys = ("commit", "version", "wheel", "sha256", "path", "requirement")
                build = {key: build[key] for key in keys if key in build}
                build["path"] = str(Path(file).parent.resolve() / build["path"])
                selected[name] = {"commit": build["commit"], "build": build}
                if entry.get("local_edits"):
                    selected[name] |= {key: entry[key] for key in ("path", "tree", "local_edits") if key in entry}
            elif entry:
                selected[name] = entry
            else:
                raise SystemExit(f"{file} names no source for {name}")
            if not is_commit(str(selected[name].get("commit"))):
                raise SystemExit(f"{file} gives no full commit for {name}")
        return selected
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
        raise SystemExit(f"cannot read the sources file {file}: {type(error).__name__}: {error}") from None


def verify(name: str, entry: dict) -> None:
    """Fail before anything is installed when a local input is not what the selection says."""
    if "build" in entry:
        found = file_sha256(entry["build"]["path"])
        if found != entry["build"].get("sha256"):
            raise SystemExit(f"the {name} wheel {entry['build']['path']} has SHA-256 {found}, "
                             f"not the recorded {entry['build'].get('sha256')}")
    elif entry.get("local_edits"):
        if not entry.get("path"):
            raise SystemExit(f"{name} has local edits but no checkout path to read them from")
        now = checkout(entry["path"])
        if (now["commit"], now.get("tree")) != (entry["commit"], entry.get("tree")):
            raise SystemExit(f"the {name} checkout {entry['path']} changed since it was selected")
    elif entry.get("path"):
        git(entry["path"], "cat-file", "-e", entry["commit"] + "^{commit}")


def requirement(name: str, entry: dict, python: str, work: Path) -> str:
    """The pip requirement that installs exactly this source. A checkout with local edits becomes a wheel first."""
    if "build" in entry:
        return f"{name} @ {Path(entry['build']['path']).as_uri()}#sha256={entry['build']['sha256']}"
    if entry.get("local_edits"):
        files, wheels = work / name / "files", work / name / "wheel"
        now = checkout(entry["path"], export=files)
        if (now["commit"], now.get("tree")) != (entry["commit"], entry["tree"]):
            raise SystemExit(f"the {name} checkout {entry['path']} changed since it was selected")
        subprocess.run([python, "-m", "pip", "wheel", "--no-deps", "-w", str(wheels), str(files)], check=True)
        wheel, = wheels.glob("*.whl")
        entry["build"] = {"commit": entry["commit"], "wheel": wheel.name, "sha256": file_sha256(wheel)}
        return f"{name} @ {wheel.as_uri()}#sha256={entry['build']['sha256']}"
    if entry.get("path"):
        return f"{name} @ git+{Path(entry['path']).as_uri()}@{entry['commit']}"
    return f"{name} @ git+{entry.get('repo') or repository(name)}@{entry['commit']}"


PROBE = """
import json, sys
from importlib import metadata
found = {d.metadata["Name"].lower().replace("_", "-"): d for d in reversed(list(metadata.distributions()))}
print(json.dumps({n: [found[n].version, json.loads(found[n].read_text("direct_url.json") or "null")]
                  for n in sys.argv[1:] if n in found}))
"""


def installed(python: str) -> dict[str, dict]:
    """The version of each OS package an environment holds, with its Git commit or wheel digest where pip knows one."""
    run = subprocess.run([python, "-P", "-c", PROBE, *packages()], check=True, capture_output=True, text=True)
    found = {}
    for name, (version, direct) in json.loads(run.stdout).items():
        found[name] = {"version": version}
        if direct is not None:
            found[name] |= {"commit": (direct.get("vcs_info") or {}).get("commit_id"),
                            "sha256": ((direct.get("archive_info") or {}).get("hashes") or {}).get("sha256")}
    return found


def holds_reference(found: dict[str, dict]) -> bool:
    """Whether these are the exact packages of the hashed lock (from the index, or the same wheel files)."""
    pins = json.loads((ROOT / "versions.lock.json").read_text(encoding="utf-8"))["packages"]
    return all(found.get(name) in ({"version": pin["version"]},
                                   {"version": pin["version"], "commit": None, "sha256": pin["sha256"]})
               for name, pin in pins.items())


def check_installed(selected: dict[str, dict], found: dict[str, dict]) -> None:
    """Fail unless each package really comes from its selected source."""
    for name, entry in selected.items():
        key, wanted = ("sha256", entry["build"]["sha256"]) if "build" in entry else ("commit", entry["commit"])
        got = found.get(name, {})
        if got.get(key) != wanted:
            raise SystemExit(f"{name} was not installed from the selected {key} {wanted}: found {got or 'nothing'}")
        stated = entry.get("build", {}).get("version")
        if stated not in (None, got["version"]):
            raise SystemExit(f"the {name} wheel is version {got['version']}, but its build record says {stated}")


def third_party_requirements() -> str:
    """The hashed runtime lock without the OS packages, which come from Git instead."""
    names = set(packages())
    kept = [line for line in RUNTIME_LOCK.read_text(encoding="utf-8").splitlines()
            if line.partition("==")[0].strip() not in names]
    return "\n".join(kept) + "\n"


# `pip check` problems that are documented dependency gaps (see the roadmap), one regular expression per line.
KNOWN_GAPS = (re.compile(r"os-optics-kit \S+ requires cadquery-ocp-novtk, which is not installed\."),)


def unexpected_problems(pip_check_output: str) -> list[str]:
    """The lines of ``pip check`` output that are not a documented dependency gap."""
    lines = [line.strip() for line in pip_check_output.splitlines() if line.strip()]
    return [line for line in lines if line != "No broken requirements found."
            and not any(gap.fullmatch(line) for gap in KNOWN_GAPS)]


def check_dependencies(python: str = sys.executable) -> None:
    """Fail when sibling main declares a requirement that the hashed third-party lock does not meet."""
    run = subprocess.run([python, "-m", "pip", "check"], capture_output=True, text=True)
    if run.stderr:
        print(run.stderr, file=sys.stderr, end="")
    if run.returncode not in (0, 1) or (run.returncode == 1 and not run.stdout.strip()):
        raise SystemExit(f"pip check exited with code {run.returncode}: {run.stdout.strip()}")
    problems = unexpected_problems(run.stdout)
    excluded = [line for line in problems
                if any(f"has requirement {name}" in line and f"but you have {name} " in line for name in packages())]
    if excluded:
        raise SystemExit("the selected OS packages exclude each other:\n  " + "\n  ".join(problems)
                         + "\nSelect packages built to agree: name their wheels under `builds` in a --sources file.")
    if problems:
        raise SystemExit("sibling main needs dependencies the runtime lock does not provide:\n  " + "\n  ".join(problems))
    print("pip check: only documented dependency gaps", flush=True)


def install(selected: dict[str, dict], python: str = sys.executable) -> dict[str, dict]:
    """Install the locked third-party runtime and the selected OS packages. Return what the environment then holds."""
    with tempfile.TemporaryDirectory(prefix="arena-sibling-") as tmp:
        third_party = Path(tmp) / "third-party.txt"
        third_party.write_text(third_party_requirements(), encoding="utf-8")
        subprocess.run([python, "-m", "pip", "install", "--no-deps", "--require-hashes",
                        "-r", str(third_party), "-r", str(TEST_LOCK)], check=True)
        specs = [requirement(name, entry, python, Path(tmp)) for name, entry in selected.items()]
        # Without --force-reinstall pip keeps an installed package of the same version, whatever its source.
        subprocess.run([python, "-m", "pip", "install", "--no-deps", "--force-reinstall", *specs], check=True)
    found = installed(python)
    check_installed(selected, found)
    check_dependencies(python)
    return found


def new_environment(path: Path, record: dict) -> str:
    """Make the development environment ``path``, replacing only one that this tool made. Return its interpreter."""
    marker = path / ENVIRONMENT_RECORD
    if path.exists() and any(path.iterdir()) and not marker.is_file():
        raise SystemExit(f"{path} exists and is not a development environment of this tool; choose another --venv")
    if path.resolve() == Path(sys.prefix).resolve():
        raise SystemExit(f"{path} is the running environment; start this tool from another Python")
    subprocess.run([sys.executable, "-m", "venv", "--clear", str(path)], check=True)
    marker.write_text(json.dumps(record | {"installed": None}, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return str(path / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


def describe(selected: dict[str, dict]) -> dict:
    """The selection as a record that ``--sources`` reads again: a bare commit when that says everything."""
    commits, builds = {}, {}
    for name, entry in selected.items():
        source = {key: value for key, value in entry.items() if key != "build"}
        repo = (source.get("repo") or repository(name)).removesuffix(".git")
        plain = not source.get("path") and repo == repository(name)
        commits[name] = source["commit"] if plain else source
        if "build" in entry:
            builds[name] = entry["build"]
    return {"commits": commits} | ({"builds": builds} if builds else {})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--resolve-only", action="store_true", help="print the resolved commits and stop")
    parser.add_argument("--commit", action="append", default=[], metavar="NAME=SHA",
                        help="use this full commit for one package instead of its current main")
    parser.add_argument("--source", action="append", default=[], metavar="NAME=PATH",
                        help="use this local checkout for one package, local edits included")
    parser.add_argument("--sources", type=Path, metavar="FILE",
                        help="take every package from this JSON file (commits and builds) instead of the current main")
    parser.add_argument("--venv", type=Path, metavar="DIR",
                        help="install into this development environment, replaced on each run")
    parser.add_argument("--record", type=Path, metavar="FILE", help="also write what was installed to this file")
    parser.add_argument("--replace-reference", action="store_true",
                        help="allow replacing the reference lock's packages in the running environment")
    args = parser.parse_args(argv)
    names = packages()
    overrides = {}
    for item in args.commit:
        name, _, commit = item.partition("=")
        if name not in names or not is_commit(commit):
            parser.error(f"--commit takes NAME=40-hex-SHA with NAME in {names}, got {item!r}")
        overrides[name] = {"commit": commit}
    for item in args.source:
        name, _, path = item.partition("=")
        if name not in names or not path or name in overrides:
            parser.error(f"--source takes NAME=PATH once per package, with NAME in {names}, got {item!r}")
        overrides[name] = checkout(path)
    rest = [name for name in names if name not in overrides]
    chosen = read_sources(args.sources, rest) if args.sources else {name: {"commit": resolve(name)} for name in rest}
    selected = {name: overrides.get(name) or chosen[name] for name in names}
    for name, entry in selected.items():
        verify(name, entry)
    record = ({} if args.sources else {"branch": BRANCH}) | describe(selected)
    print(json.dumps(record, indent=1, sort_keys=True), flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as out:
            out.write("### Sibling main under test\n\n| Package | Commit |\n| --- | --- |\n")
            out.writelines(f"| {name} | [`{entry['commit'][:12]}`]({repository(name)}/commit/{entry['commit']}) |\n"
                           for name, entry in selected.items())
    if args.resolve_only:
        return 0
    if args.venv:
        python = new_environment(args.venv, record)
    elif holds_reference(installed(sys.executable)) and not args.replace_reference:
        raise SystemExit("this environment holds the reference lock's exact packages: use --venv DIR for development "
                         "sources, or --replace-reference to replace them here")
    else:
        python = sys.executable
    record["installed"] = install(selected, python)
    text = json.dumps(record | describe(selected), indent=1, sort_keys=True) + "\n"
    for file in filter(None, (args.venv and args.venv / ENVIRONMENT_RECORD, args.record)):
        file.write_text(text, encoding="utf-8")
    if args.venv:
        print(f"Development environment ready: {python}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
