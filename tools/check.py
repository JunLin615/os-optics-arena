"""Verify the bootstrap contracts without downloading dependencies."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


for name in ("README.md", "CONSTITUTION.md", "ROADMAP.md", "AGENTS.md", "CONTRIBUTING.md", "docs/architecture.md", "docs/ci.md",
             "fixtures/a1/README.md", "docs/osdes/metrics.md",
             "docs/osdes/engineering.md", "docs/osdes/scoring.md"):
    document = (ROOT / name).read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)# ]+)(?:#[^)]*)?\)", document):
        if not target.startswith("https://"):
            require(((ROOT / name).parent / target).exists(), f"{name} has a broken link to {target}")

require((ROOT / "LICENSE").read_text().startswith("MIT License\n"), "Expected MIT")

baseline = load("versions.lock.json")
require(baseline["schema"] == "os-optics-arena.baseline.v1", "Baseline schema")
require(baseline["purpose"] == "development", "Expected development lock")
pins = baseline["packages"]
require(set(pins) == {"os-optics", "os-optics-kit", "os-optics-lens"}, "OS inputs")
for name, pin in pins.items():
    require(re.fullmatch(r"\d+\.\d+\.\d+", pin["version"]), f"Unpinned {name}")
    expected = f"{name.replace('-', '_')}-{pin['version']}-py3-none-any.whl"
    require(pin["file"] == expected, f"Wrong wheel name for {name}")
    require(re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), f"Missing digest for {name}")

catalog = baseline["catalog"]
require(re.fullmatch(r"\d{4}-\d{2}-\d{2}\.\d+", catalog["release"]), "Catalog release")
require(re.fullmatch(r"[0-9a-f]{64}", catalog["sha256"]), "Catalog digest")

runtime = {}
for line in (ROOT / "requirements" / "runtime-py312-linux-x86_64.txt").read_text().splitlines():
    if line and not line.startswith("#"):
        spec, _, digest = line.partition(" --hash=sha256:")
        name, _, version = spec.partition("==")
        require(re.fullmatch(r"[0-9a-f]{64}", digest.strip()), f"Unhashed runtime requirement {name}")
        runtime[name] = (version, digest.strip())
for name, pin in pins.items():
    require(runtime.get(name) == (pin["version"], pin["sha256"]), f"Runtime lock disagrees with versions.lock.json on {name}")

season = load("seasons/2027-S1/season.json")
require(season["id"] == "2027-S1" and season["quarter"] == "2027-Q1", "Season identity")
require(season["tracks"] == ["portrait", "microscopy", "spectroscopy"], "S1 tracks")
require(season["status"] == "draft", "Implement the launch checks before opening intake")
print("Arena foundation OK. S1 is a draft.")
