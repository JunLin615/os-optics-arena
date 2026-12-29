"""The sibling-main install tool: the lock and dependency filters, and development inputs beside the reference."""

import hashlib
import importlib.util
import json
import subprocess
import zipfile
from importlib import metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("install_sibling_main", ROOT / "tools" / "install_sibling_main.py")
tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tool)


def test_the_third_party_lock_drops_exactly_the_os_packages_and_keeps_every_hash():
    kept = tool.third_party_requirements().splitlines()
    full = (ROOT / "requirements" / "runtime-py312-linux-x86_64.txt").read_text().splitlines()
    names = set(tool.packages())
    assert names == {"os-optics", "os-optics-kit", "os-optics-lens"}
    assert [line for line in full if line.partition("==")[0] not in names] == kept
    assert not any(line.partition("==")[0] in names for line in kept)
    assert all("--hash=sha256:" in line for line in kept if line and not line.startswith("#"))


def test_pip_check_tolerates_only_the_documented_gap():
    assert tool.unexpected_problems("No broken requirements found.\n") == []
    assert tool.unexpected_problems("os-optics-kit 0.9.0 requires cadquery-ocp-novtk, which is not installed.\n") == []
    drift = "os-optics 0.19.0 has requirement numpy>=2.6, but you have numpy 2.5.5."
    new = "os-optics 0.19.0 requires matplotlib, which is not installed."
    output = f"os-optics-kit 0.10.0 requires cadquery-ocp-novtk, which is not installed.\n{drift}\n{new}\n"
    assert tool.unexpected_problems(output) == [drift, new]


@pytest.mark.parametrize("code, stdout, fails", [
    (0, "No broken requirements found.", False),
    (1, "os-optics-kit 0.9.0 requires cadquery-ocp-novtk, which is not installed.", False),
    (1, "", True), (2, "", True), (1, "a missing package", True),
])
def test_dependency_exit_code_and_stderr(monkeypatch, capsys, code, stdout, fails):
    result = subprocess.CompletedProcess([], code, stdout, "a pip warning\n")
    monkeypatch.setattr(tool.subprocess, "run", lambda *args, **kwargs: result)
    if fails:
        with pytest.raises(SystemExit):
            tool.check_dependencies()
    else:
        tool.check_dependencies()
    assert "a pip warning" in capsys.readouterr().err


COMMITS = {"os-optics": "a" * 40, "os-optics-kit": "b" * 40, "os-optics-lens": "c" * 40}
KIT_NEEDS = {"os-optics-kit": "os-optics>=0.18,<0.19"}


def _wheel(folder, name, version):
    """A minimal installable wheel, as a component's own build would leave it, and its build record."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = name.replace("-", "_")
    path = folder / f"{stem}-{version}-py3-none-any.whl"
    info = f"{stem}-{version}.dist-info"
    needs = f"Requires-Dist: {KIT_NEEDS[name]}\n" if name in KIT_NEEDS else ""
    files = {f"{stem}.py": f"commit = {COMMITS[name]!r}\n",
             f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n{needs}",
             f"{info}/WHEEL": "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    with zipfile.ZipFile(path, "w") as wheel:
        for file, text in files.items():
            wheel.writestr(file, text)
        wheel.writestr(f"{info}/RECORD", "".join(f"{file},,\n" for file in (*files, f"{info}/RECORD")))
    return {"commit": COMMITS[name], "version": version, "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _sources(folder, engine="0.18.0+git.aaaaaaa", **changes):
    versions = {"os-optics": engine, "os-optics-kit": "0.9.0+git.bbbbbbb", "os-optics-lens": "0.3.0+git.ccccccc"}
    builds = {name: _wheel(folder, name, version) for name, version in versions.items()}
    file = folder / "sources.json"
    file.write_text(json.dumps({"commits": COMMITS, "builds": builds} | changes))
    return file


@pytest.fixture
def offline(tmp_path, monkeypatch):
    """The real pip and venv, without the third-party downloads."""
    lock = tmp_path / "empty.txt"
    lock.write_text("# nothing\n")
    monkeypatch.setattr(tool, "TEST_LOCK", lock)
    monkeypatch.setattr(tool, "third_party_requirements", lambda: "# nothing\n")
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


def _reference():
    """Everything a development install must leave alone: the frozen files and the running environment."""
    frozen = [ROOT / "versions.lock.json", ROOT / "RULES.md"]
    frozen += [path for folder in ("requirements", "seasons", "challenges") for path in (ROOT / folder).rglob("*.*")]
    return ({path: path.read_bytes() for path in frozen},
            {d.metadata["Name"]: (d.version, d.read_text("direct_url.json")) for d in metadata.distributions()})


def test_switching_development_inputs_leaves_the_reference_alone(tmp_path, offline):
    from os_eval.evaluate import _source
    before, venv = _reference(), tmp_path / "dev"
    for version in ("0.18.0+git.aaaaaaa", "0.18.0+git.aaaaaaa.d1234567"):
        sources = _sources(tmp_path / version, version)
        assert tool.main(["--venv", str(venv), "--sources", str(sources)]) == 0
        record = json.loads((venv / tool.ENVIRONMENT_RECORD).read_text())
        digest = json.loads(sources.read_text())["builds"]["os-optics"]["sha256"]
        assert record["installed"]["os-optics"] == {"version": version, "commit": None, "sha256": digest}
        engine, = metadata.distributions(name="os-optics", path=[str(next(venv.glob("lib/*/site-packages")))])
        # A result's runtime record: the reference packages have no source of their own (None).
        assert engine.version == version and _source(engine) == {"kind": "archive", "sha256": digest}
    assert _reference() == before
    found = tool.installed(str(venv / "bin" / "python"))
    assert not tool.holds_reference(found)


def test_packages_that_exclude_each_other_are_reported_with_the_way_out(tmp_path, offline):
    sources = _sources(tmp_path / "wheels", "0.19.0+git.aaaaaaa")
    with pytest.raises(SystemExit, match=r"(?s)os-optics-kit .* has requirement os-optics.*0\.19\.0.*builds"):
        tool.main(["--venv", str(tmp_path / "dev"), "--sources", str(sources)])
    assert json.loads((tmp_path / "dev" / tool.ENVIRONMENT_RECORD).read_text())["installed"] is None


def test_an_incomplete_stale_or_altered_selection_stops_before_installing(tmp_path, offline):
    folder, venv = tmp_path / "wheels", tmp_path / "dev"

    def refused(file):
        with pytest.raises(SystemExit) as stop:
            tool.main(["--venv", str(venv), "--sources", str(file)])
        assert not venv.exists()
        return str(stop.value)

    assert "no source for os-optics-kit" in refused(_sources(folder, commits={"os-optics": "a" * 40}, builds={}))
    assert "os-optics wheel was built from" in refused(_sources(folder, commits=COMMITS | {"os-optics": "d" * 40}))
    file = _sources(folder)
    with open(json.loads(file.read_text())["builds"]["os-optics-lens"]["path"], "ab") as wheel:
        wheel.write(b"x")
    assert "os-optics-lens wheel" in refused(file)


def test_only_the_exact_locked_packages_count_as_the_reference(monkeypatch):
    pins = json.loads((ROOT / "versions.lock.json").read_text())["packages"]
    reference = {name: {"version": pin["version"]} for name, pin in pins.items()}
    assert tool.holds_reference(reference)
    assert not tool.holds_reference(reference | {"os-optics": {"version": pins["os-optics"]["version"],
                                                               "commit": "a" * 40, "sha256": None}})
    monkeypatch.setattr(tool, "installed", lambda python: reference)
    monkeypatch.setattr(tool, "install", lambda *args: pytest.fail("replaced the reference"))
    commits = [part for name, commit in COMMITS.items() for part in ("--commit", f"{name}={commit}")]
    with pytest.raises(SystemExit, match="--venv"):
        tool.main(commits)


def test_a_checkout_is_described_by_what_its_files_hold(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path / "repo"), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("one\n")
    (repo / "b.py").write_text("one\n")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    clean = tool.checkout(repo)
    assert "local_edits" not in clean and "tree" not in clean
    (repo / "a.py").write_text("two\n")
    (repo / "b.py").unlink()
    (repo / "new.py").write_text("new\n")
    dirty = tool.checkout(repo, export=tmp_path / "copy")
    assert dirty["commit"] == clean["commit"] and dirty["local_edits"] == ["a.py", "b.py", "new.py"]
    assert {path.name: path.read_text() for path in (tmp_path / "copy").iterdir()} == {"a.py": "two\n", "new.py": "new\n"}
    tool.verify("os-optics", dirty)
    (repo / "a.py").write_text("three\n")
    with pytest.raises(SystemExit, match="os-optics checkout .* changed"):
        tool.verify("os-optics", dirty)


def test_new_environment_returns_its_own_interpreter(tmp_path):
    target = tmp_path / "local dev"
    python = tool.new_environment(target, {})
    prefix = subprocess.check_output([python, "-c", "import sys; print(sys.prefix)"], text=True)
    assert Path(prefix.strip()).samefile(target)
