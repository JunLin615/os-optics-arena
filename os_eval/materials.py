"""The OSDES material table and the check that a submitted material is exactly a listed one.

A Project carries its glasses inline (``model_materials``). An entrant could otherwise name a glass ``N-BK7`` and give
it an invented dispersion, a gradient index or a thermo-optic law. Every material a lens medium uses must therefore
match a table entry by ``material_id`` and by its dispersion law, compared coefficient by coefficient as exact
decimals; its absorption must equal the table's; its valid band must cover every challenge wavelength; and it may
carry no other physics field (``gradient``, ``axial_gradient``, ``birefringence``, ``index_reference``,
``thermo_optic``, ``bulk_loss``, scattering): only the labels ``display_name`` and ``basis`` besides the checked
fields are allowed.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .errors import invalid

SCHEMA = "os-eval.materials.v1"


@dataclass(frozen=True)
class MaterialEntry:
    material_id: str
    density_g_cm3: float
    price_index: float
    model_material: dict


@dataclass(frozen=True)
class MaterialTable:
    table_id: str
    version: str
    entries: dict
    sha256: str

    def get(self, material_id: str) -> MaterialEntry | None:
        return self.entries.get(material_id)


def load_material_table(path) -> MaterialTable:
    data = Path(path).read_bytes()
    document = json.loads(data.decode("utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"{path}: expected schema {SCHEMA}")
    entries = {}
    for row in document["materials"]:
        entry = MaterialEntry(row["material_id"], float(row["density_g_cm3"]), float(row["price_index"]), row["model_material"])
        if entry.material_id in entries or entry.model_material.get("material_id") != entry.material_id:
            raise ValueError(f"{path}: duplicate or inconsistent material {entry.material_id}")
        if not (entry.density_g_cm3 > 0 and entry.price_index > 0):
            raise ValueError(f"{path}: {entry.material_id} needs a positive density and price index")
        entries[entry.material_id] = entry
    return MaterialTable(document["table_id"], document["version"], entries, hashlib.sha256(data).hexdigest())


def _decimal(value) -> Decimal | None:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _same_law(submitted: dict, reference: dict) -> bool:
    if not isinstance(submitted, dict) or submitted.get("kind") != reference.get("kind"):
        return False
    if set(submitted) != set(reference):
        return False
    for key, ref_values in reference.items():
        if key == "kind":
            continue
        values = submitted.get(key)
        if not isinstance(values, list) or len(values) != len(ref_values):
            return False
        for a, b in zip(values, ref_values):
            da, db = _decimal(a), _decimal(b)
            if da is None or da != db:
                return False
    return True


#: Keys a submitted material row may carry: the checked physics and two free-text labels.
ALLOWED_KEYS = {"material_id", "display_name", "basis", "dispersion", "absorption_coefficient_per_mm", "valid_band_nm"}


def check_material(material: dict, table: MaterialTable, wavelengths_nm, location: str) -> MaterialEntry:
    """Return the table entry the submitted ``model_materials`` row is, or raise an INVALID_SUBMISSION error."""
    if not isinstance(material, dict):
        raise invalid("MATERIAL_INVALID", "a model_materials entry must be an object", location)
    extra = sorted(set(material) - ALLOWED_KEYS)
    if extra:
        raise invalid("MATERIAL_PHYSICS_NOT_ALLOWED", f"OSDES materials carry no {', '.join(extra)}", location)
    material_id = material.get("material_id")
    if not isinstance(material_id, str):
        raise invalid("MATERIAL_INVALID", "material_id must be a string", location)
    entry = table.get(material_id)
    if entry is None:
        raise invalid("MATERIAL_NOT_LISTED", f"material {material_id!r} is not in the OSDES table {table.table_id} {table.version}", location)
    reference = entry.model_material
    if not _same_law(material.get("dispersion"), reference["dispersion"]):
        raise invalid("MATERIAL_DISPERSION_MISMATCH",
                      f"material {material_id!r} does not carry the OSDES dispersion law of {material_id}", location)
    stated = material.get("absorption_coefficient_per_mm")
    if stated is None or _decimal(stated) != _decimal(reference["absorption_coefficient_per_mm"]):
        raise invalid("MATERIAL_ABSORPTION_MISMATCH",
                      f"material {material_id!r} must state the OSDES bulk absorption {reference['absorption_coefficient_per_mm']} per mm", location)
    band = material.get("valid_band_nm") if isinstance(material.get("valid_band_nm"), dict) else {}
    low, high = _decimal(band.get("min_nm")), _decimal(band.get("max_nm"))
    if low is None or high is None or any(not (float(low) <= w <= float(high)) for w in wavelengths_nm):
        raise invalid("MATERIAL_BAND_TOO_NARROW", f"material {material_id!r} has no valid band covering the challenge wavelengths", location)
    return entry


def sellmeier_index(entry: MaterialEntry, wavelength_nm: float) -> float:
    """Index of the table's Sellmeier law at a vacuum wavelength (for geometry checks and tests, not for tracing)."""
    law = entry.model_material["dispersion"]
    lam2 = (wavelength_nm / 1000.0) ** 2
    total = 1.0 + sum(float(b) * lam2 / (lam2 - float(c)) for b, c in zip(law["b"], law["c_um2"]))
    return math.sqrt(total)
