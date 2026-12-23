"""The sibling-main install tool's offline parts: the third-party lock filter and the dependency check filter."""

import importlib.util
from pathlib import Path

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
