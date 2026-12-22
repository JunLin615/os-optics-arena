"""Rebuild the A1 fixture Projects from their prescriptions (provenance tool; the outputs are committed).

    python tools/build_fixtures.py            # rewrite fixtures/a1/*/project.json
    python tools/build_fixtures.py --check    # fail if a committed Project differs from a fresh build

Each Project is the pinned Engine's own import of ``prescription.csv`` (``os-optics project import-prescription
--glass-source inline``) placed on the design Z axis, with the image plane at the last thickness behind the last
surface and one on-axis demonstration source. OS Eval replaces that source with the challenge fields.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "a1"


def image_distance(csv_path: Path) -> float:
    rows = [line for line in csv_path.read_text().splitlines() if line and not line.startswith("#")]
    start = rows.index("[surfaces]") + 2
    table = []
    for line in rows[start:]:
        if line.startswith("["):
            break
        table.append(line.split(","))
    return sum(float(r[2]) for r in table)


def build(csv_path: Path) -> dict:
    out = subprocess.run([sys.executable, "-m", "os_optics", "project", "import-prescription", str(csv_path.name),
                          "--glass-source", "inline"], cwd=csv_path.parent, check=True, capture_output=True, text=True)
    imported = json.loads(out.stdout)
    lens = {"custom_part": {"custom_part_key": "LENS", "description": csv_path.parent.name},
            "instance_id": "LENS", "optical_model_id": imported["model_id"], "optical_role": "lens",
            "nominal_pose": {"position_mm": [0.0, 0.0, 0.0], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0]},
            "retained_dofs": [], "selected_parameters": []}
    source = {"custom_part": {"custom_part_key": "DEMO", "description": "on-axis demonstration source (replaced by OS Eval)"},
              "instance_id": "DEMO", "optical_role": "source",
              "nominal_pose": {"position_mm": [0.0, 0.0, -20.0], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0]},
              "retained_dofs": [], "selected_parameters": [],
              "source_model": {"model_kind": "GAUSSIAN_BEAM", "wavelength_nm": 587.5618, "power_w": 0.001, "m2": 1.0,
                               "waist_radius_mm": 1.0, "waist_position_mm": 0.0,
                               "polarization": {"kind": "LINEAR", "angle_deg": 0.0}}}
    return {"schema": "opensci.project", "project_schema_version": "2.0", "design_intent": "OPTICAL_SYSTEM",
            "environment": {"air_model": "EDLEN_1953_OPTICSTUDIO", "pressure_pa": "0", "temperature_c": "20"},
            "components": [lens, source], "optical_models": imported["optical_models"],
            "model_materials": imported["model_materials"], "model_coatings": imported["model_coatings"],
            "observations": [{"observation_id": "image", "absorbing": True, "medium": "air",
                              "aperture": {"shape": "circle", "radius_mm": 12.0},
                              "pose": {"position_mm": [0.0, 0.0, image_distance(csv_path)], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0]}}],
            "targets": []}


def text(document: dict) -> str:
    return json.dumps(document, indent=1, sort_keys=True) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    stale = []
    for csv_path in sorted(FIXTURES.glob("*/prescription.csv")):
        target = csv_path.parent / "project.json"
        fresh = text(build(csv_path))
        if args.check:
            if not target.is_file() or target.read_text() != fresh:
                stale.append(str(target.relative_to(ROOT)))
        else:
            target.write_text(fresh)
    if stale:
        print("stale fixtures: " + ", ".join(stale))
        return 1
    print("fixtures checked" if args.check else "fixtures written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
