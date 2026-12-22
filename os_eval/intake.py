"""Read a submitted native Project and check it against a challenge's submission rules.

The check separates three outcomes. A malformed input or a broken rule is ``INVALID_SUBMISSION``; a valid Project in a
form the A1 evaluation model does not cover is ``OUT_OF_SCOPE``; anything else becomes a ``Submission`` holding the
lens geometry and the parts of the Project the evaluator uses.

What OS Eval takes from the Project: the lens component (one ``custom_part`` whose declared model is a ``COMPOUND`` of
coaxial ``SURFACE_SEQUENCE`` elements and exactly one circular ``APERTURE_STOP``), the materials those elements use,
and the axial position of the observation plane named by the challenge (the image plane). What it checks against the
challenge: the propagation environment must be stated and give exactly the challenge's temperature and pressure (an
absent environment is refused, even where the Engine's default air would match), and every element's valid
band must cover the challenge wavelengths. What it ignores and reports: light sources, targets, other observation
planes, the image plane's own aperture, acceptance and detection, the declared system aperture, and the compute and
numerical settings. The evaluator builds its own trace document from the lens, the environment and the image plane
position, places its own field sources and derives the entrance pupil from the physical stop, so an entrant cannot
choose the conditions under which it is measured.

Order: the Engine's schema parse runs first, so a malformed document is ``INVALID_SUBMISSION`` and never an exception;
the A1 form checks follow, so a valid but unsupported form is ``OUT_OF_SCOPE``; the Engine's full lowering (solid
checks) runs last.
"""

from __future__ import annotations

import hashlib
import json
import math
from decimal import Decimal, InvalidOperation
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .errors import invalid, out_of_scope
from .geometry import Element, LensGeometry, Piece, Stop, Surface
from .materials import MaterialTable, check_material

MAX_PROJECT_BYTES = 4 * 1024 * 1024
RESERVED_INSTANCE_PREFIX = "OSEVAL"
_IDENTITY = (1.0, 0.0, 0.0, 0.0)
_POSE_TOL = 1e-9
_SURFACE_KEYS = {"surface_id", "vertex_z_mm", "radius_mm", "clear_radius_mm", "edge_radius_mm", "traced", "status"}
_SEQUENCE_KEYS = {"model_kind", "model_version", "fidelity", "surfaces", "media", "edge_radius_mm", "valid_band_nm",
                  "approximations", "status"}
_STOP_KEYS = {"model_kind", "model_version", "opening_radius_mm", "edge_radius_mm", "plane_z_mm", "status"}
_COMPOUND_KEYS = {"model_kind", "model_version", "members", "envelope", "ports"}
_MODEL_WRAPPER_KEYS = {"model_id", "display_name", "model"}
_PROJECT_KEYS_USED = {"schema", "project_schema_version", "components", "optical_models", "model_materials",
                      "model_coatings", "observations", "targets", "environment", "system_aperture", "design_intent",
                      "compute_budget", "numerical_settings", "materials", "configurations"}


@dataclass
class Submission:
    document: dict
    project_sha256: str
    lens_instance_id: str
    lens_model_id: str
    geometry: LensGeometry
    materials: dict                     # material_id -> MaterialEntry
    image_observation: dict
    notes: list = field(default_factory=list)


def _unique_object(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate object key")
    return dict(pairs)


def _refuse_constant(name):
    raise ValueError(f"non-finite number {name}")


def parse_json_bytes(data: bytes):
    """Strict JSON: UTF-8, no duplicate keys, no NaN or Infinity. Raises ``ValueError`` for any malformed input."""
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_refuse_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:  # JSONDecodeError is a ValueError
        raise ValueError(str(exc) or type(exc).__name__) from None


def read_project(path) -> tuple[dict, str]:
    """Return the parsed Project and the SHA-256 of its exact bytes."""
    path = Path(path)
    if not path.is_file():
        raise invalid("PROJECT_MISSING", "no Project file at this path", str(path))
    if path.stat().st_size > MAX_PROJECT_BYTES:
        raise invalid("PROJECT_TOO_LARGE", f"the Project file exceeds {MAX_PROJECT_BYTES} bytes", str(path))
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_PROJECT_BYTES + 1)
    except OSError as exc:
        raise invalid("PROJECT_UNREADABLE", f"the Project file cannot be read: {exc.strerror or exc}", str(path)) from None
    if len(data) > MAX_PROJECT_BYTES:
        raise invalid("PROJECT_TOO_LARGE", f"the Project file exceeds {MAX_PROJECT_BYTES} bytes", str(path))
    try:
        document = parse_json_bytes(data)
    except ValueError as exc:
        raise invalid("PROJECT_NOT_JSON", f"the Project is not strict UTF-8 JSON: {exc}", str(path)) from None
    return document, hashlib.sha256(data).hexdigest()


def _number(value, location: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise invalid("NUMBER_INVALID", f"expected a number, found {value!r}", location) from None
    if not math.isfinite(number):
        raise invalid("NUMBER_INVALID", f"expected a finite number, found {value!r}", location)
    return number


def _exact(value, location: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise invalid("NUMBER_INVALID", f"expected a decimal number, found {value!r}", location) from None
    if not number.is_finite():
        raise invalid("NUMBER_INVALID", f"expected a finite number, found {value!r}", location)
    return number


def _pose(pose: dict | None, location: str) -> tuple[list, list]:
    pose = pose or {}
    position = [_number(v, location) for v in pose.get("position_mm", [0.0, 0.0, 0.0])]
    quaternion = [_number(v, location) for v in pose.get("quaternion_wxyz", _IDENTITY)]
    if len(position) != 3 or len(quaternion) != 4:
        raise invalid("POSE_INVALID", "a pose needs position_mm[3] and quaternion_wxyz[4]", location)
    return position, quaternion


def _require_coaxial(pose: dict | None, location: str) -> float:
    position, quaternion = _pose(pose, location)
    norm = math.sqrt(sum(q * q for q in quaternion))
    q = [v / norm for v in quaternion] if norm else quaternion
    if q[0] < 0:
        q = [-v for v in q]
    if abs(position[0]) > _POSE_TOL or abs(position[1]) > _POSE_TOL or any(abs(a - b) > _POSE_TOL for a, b in zip(q, _IDENTITY)):
        raise out_of_scope("NOT_COAXIAL", "A1 evaluates centred systems only: every lens part and the image plane must lie on the "
                           "design Z axis with the identity orientation", location)
    return position[2]


def _engine_parses(document: dict) -> None:
    from os_optics.local import load_project
    try:
        load_project(document)
    except Exception as exc:  # the Engine's own refusal text names the problem
        raise invalid("PROJECT_REJECTED", f"the OS Optics Engine refuses the Project: {exc}") from None


def _engine_accepts(document: dict) -> None:
    from os_optics.local import lower_project
    try:
        lower_project(document, None, require_pattern_files=False)
    except Exception as exc:
        raise invalid("PROJECT_REJECTED", f"the OS Optics Engine refuses the Project: {exc}") from None


def _check_environment(document: dict, conditions) -> None:
    env = document.get("environment")
    if not isinstance(env, dict):
        raise invalid("ENVIRONMENT_MISMATCH", f"the Project must state the challenge environment "
                      f"(temperature_c {conditions.temperature_c:g}, pressure_pa {conditions.pressure_pa:g})", "environment")
    temperature = _exact(env.get("temperature_c", "20"), "environment/temperature_c")
    pressure = _exact(env.get("pressure_pa", "101325"), "environment/pressure_pa")
    if temperature != Decimal(repr(conditions.temperature_c)) or pressure != Decimal(repr(conditions.pressure_pa)):
        raise invalid("ENVIRONMENT_MISMATCH", f"environment {temperature:g} C, {pressure:g} Pa differs from the challenge's "
                      f"{conditions.temperature_c:g} C, {conditions.pressure_pa:g} Pa", "environment")


def check_submission(document: dict, project_sha256: str, challenge, table: MaterialTable) -> Submission:
    rules = challenge.submission
    if table.sha256 != rules.material_table_sha256:
        raise ValueError("the material table is not the one the challenge is bound to")
    if not isinstance(document, dict) or document.get("schema") != "opensci.project" or document.get("project_schema_version") != "2.0":
        raise invalid("PROJECT_SCHEMA", "expected an OS Optics Project (schema opensci.project, project_schema_version 2.0)")
    _engine_parses(document)
    if document.get("configurations"):
        raise out_of_scope("CONFIGURATIONS", "A1 evaluates a single-state Project; configurations are not supported", "configurations")
    if document.get("materials"):
        raise out_of_scope("CATALOG_MATERIALS", "A1 Projects declare their glasses in model_materials only", "materials")
    _check_environment(document, challenge.conditions)
    notes = []
    extra = sorted(set(document) - _PROJECT_KEYS_USED)
    if extra:
        notes.append({"severity": "INFO", "code": "PROJECT_FIELDS_IGNORED", "message": f"not used by the evaluator: {', '.join(extra)}"})

    components = document.get("components") or []
    sources = [c for c in components if c.get("optical_role") == "source"]
    optics = [c for c in components if c.get("optical_role") != "source"]
    if sources:
        notes.append({"severity": "INFO", "code": "SOURCES_REPLACED",
                      "message": f"{len(sources)} submitted source(s) ignored; OS Eval places the challenge fields itself"})
    for key, code, why in (("targets", "TARGETS_IGNORED", "OS Eval computes its own metrics"),
                           ("system_aperture", "SYSTEM_APERTURE_REPLACED", "OS Eval derives the pupil from the stop"),
                           ("compute_budget", "SETTINGS_REPLACED", "OS Eval sets its own trace budget"),
                           ("numerical_settings", "SETTINGS_REPLACED", "OS Eval uses the Engine defaults")):
        if document.get(key):
            notes.append({"severity": "INFO", "code": code, "message": f"submitted {key} ignored; {why}"})
    if len(optics) != 1 or optics[0].get("optical_role") != "lens":
        raise out_of_scope("LENS_FORM", "A1 evaluates exactly one lens component (sources aside); found roles "
                           f"{sorted(c.get('optical_role') for c in optics)}", "components")
    lens = optics[0]
    if str(lens.get("instance_id", "")).upper().startswith(RESERVED_INSTANCE_PREFIX):
        # The evaluator's own sources are named OSEVAL-<field>[-P|-DL|-DM] in the trace document.
        raise invalid("RESERVED_INSTANCE_ID", f"instance ids starting with {RESERVED_INSTANCE_PREFIX!r} are reserved for "
                      "the evaluator's own components", f"components/{lens.get('instance_id')}")
    if lens.get("product") or not lens.get("optical_model_id"):
        raise out_of_scope("LENS_FORM", "the lens must be a custom_part with a declared optical model", f"components/{lens.get('instance_id')}")
    lens_z = _require_coaxial(lens.get("nominal_pose"), f"components/{lens.get('instance_id')}/nominal_pose")

    models = {m.get("model_id"): m for m in document.get("optical_models") or []}
    root = models.get(lens["optical_model_id"])
    if root is None:
        raise invalid("MODEL_MISSING", f"optical model {lens['optical_model_id']!r} is not declared", "optical_models")
    compound = root.get("model") or {}
    if compound.get("model_kind") != "COMPOUND" or set(compound) - _COMPOUND_KEYS or set(root) - _MODEL_WRAPPER_KEYS:
        raise out_of_scope("LENS_FORM", "the lens model must be a COMPOUND of surface sequences and one aperture stop "
                           "(the form 'os-optics project import-prescription' writes)", f"optical_models/{root.get('model_id')}")
    if document.get("model_coatings"):
        raise out_of_scope("COATINGS", "A1 evaluates uncoated surfaces; model_coatings must be empty", "model_coatings")

    wavelengths = [w.wavelength_nm for w in challenge.conditions.wavelengths]
    materials = {}
    for row in document.get("model_materials") or []:
        entry = check_material(row, table, wavelengths, f"model_materials/{row.get('material_id')}")
        materials[entry.material_id] = entry

    elements, stops = [], []
    for member in compound.get("members") or []:
        where = f"optical_models/{root['model_id']}/members/{member.get('member_id')}"
        if member.get("array"):
            raise out_of_scope("LENS_FORM", "lens arrays are outside A1", where)
        z0 = lens_z + _require_coaxial(member.get("pose"), where + "/pose")
        sub = models.get(member.get("model_id"))
        if sub is None:
            raise invalid("MODEL_MISSING", f"member model {member.get('model_id')!r} is not declared", where)
        if set(sub) - _MODEL_WRAPPER_KEYS:
            raise out_of_scope("LENS_FORM", f"member model fields outside A1: {sorted(set(sub) - _MODEL_WRAPPER_KEYS)}", where)
        model = sub.get("model") or {}
        kind = model.get("model_kind")
        if kind == "APERTURE_STOP":
            if set(model) - _STOP_KEYS or "opening_radius_mm" not in model or "edge_radius_mm" not in model:
                raise out_of_scope("STOP_FORM", "the stop must be a centred circular opening with a round edge and no "
                                   "obstruction or sample", where)
            stops.append(Stop(member["member_id"], z0 + _number(model.get("plane_z_mm", 0), where),
                              _number(model["opening_radius_mm"], where), _number(model["edge_radius_mm"], where)))
        elif kind == "SURFACE_SEQUENCE":
            elements.append(_element(member["member_id"], model, z0, rules, materials, where, wavelengths))
        else:
            raise out_of_scope("LENS_FORM", f"member kind {kind!r} is outside A1 (surface sequences and one stop only)", where)
    if len(stops) != 1:
        raise out_of_scope("STOP_FORM", f"exactly one aperture stop is required, found {len(stops)}", f"optical_models/{root['model_id']}")
    if not elements:
        raise invalid("LENS_EMPTY", "the lens has no glass element", f"optical_models/{root['model_id']}")

    observations = {o.get("observation_id"): o for o in document.get("observations") or []}
    image = observations.get(rules.image_observation_id)
    if image is None:
        raise invalid("IMAGE_PLANE_MISSING", f"no observation plane named {rules.image_observation_id!r}", "observations")
    if image.get("device_instance_id"):
        raise out_of_scope("IMAGE_PLANE_FORM", "the image plane must be a free observation plane", "observations")
    image_z = _require_coaxial(image.get("pose"), f"observations/{rules.image_observation_id}/pose")
    if set(image) - {"observation_id", "pose"}:
        notes.append({"severity": "INFO", "code": "IMAGE_PLANE_NORMALIZED",
                      "message": "only the image plane's position is used; OS Eval measures on its own unbounded plane"})
    extra_planes = len(observations) - 1
    if extra_planes:
        notes.append({"severity": "INFO", "code": "OBSERVATIONS_IGNORED", "message": f"{extra_planes} other observation plane(s) ignored"})

    geometry = LensGeometry(elements, stops[0], image_z)
    count = len(geometry.pieces)
    if count > rules.max_lens_elements:
        raise invalid("TOO_MANY_ELEMENTS", f"{count} glass pieces exceed the challenge limit of {rules.max_lens_elements}")
    _check_layout(geometry)
    _engine_accepts(document)   # after the form checks, so an out-of-scope form is reported as such
    used = {p.material_id for p in geometry.pieces}
    unused = sorted(set(materials) - used)
    if unused:
        notes.append({"severity": "INFO", "code": "MATERIALS_UNUSED", "message": f"declared but unused: {', '.join(unused)}"})
    return Submission(document, project_sha256, lens["instance_id"], root["model_id"], geometry,
                      {k: v for k, v in materials.items() if k in used}, image, notes)


def _element(member_id: str, model: dict, z0: float, rules, materials: dict, where: str, wavelengths) -> Element:
    extra = set(model) - _SEQUENCE_KEYS
    if extra or model.get("edge_half_widths_mm") is not None:
        raise out_of_scope("SURFACE_FORM", f"unsupported element features: {sorted(extra) or ['edge_half_widths_mm']}", where)
    if model.get("fidelity") != "SURFACE_PRESCRIPTION":
        raise out_of_scope("SURFACE_FORM", "A1 evaluates surface prescriptions (fidelity SURFACE_PRESCRIPTION)", where)
    if "edge_radius_mm" not in model:
        raise out_of_scope("SURFACE_FORM", "an element needs a round outline (edge_radius_mm)", where)
    outline = _number(model["edge_radius_mm"], where)
    band = model.get("valid_band_nm") or {}
    low, high = _number(band.get("min_nm"), where), _number(band.get("max_nm"), where)
    if any(not (low <= w <= high) for w in wavelengths):
        raise invalid("ELEMENT_BAND_TOO_NARROW", "the element's valid band must cover every challenge wavelength", where)
    rows = model.get("surfaces") or []
    media = model.get("media") or []
    if len(rows) < 2 or len(media) != len(rows) - 1:
        raise invalid("SEQUENCE_FORM", "a surface sequence needs n >= 2 surfaces and n - 1 media", where)
    surfaces = []
    for row in rows:
        here = f"{where}/surfaces/{row.get('surface_id')}"
        unsupported = set(row) - _SURFACE_KEYS
        if unsupported:
            raise out_of_scope("SURFACE_FORM", f"A1 evaluates spheres and planes without coatings or holes; found {sorted(unsupported)}", here)
        if row.get("traced") != "TRANSMITTED":
            raise out_of_scope("SURFACE_FORM", "every surface must be traced TRANSMITTED", here)
        radius = row.get("radius_mm")
        shape = "PLANE" if radius is None else "SPHERE"
        if shape not in rules.surface_shapes:
            raise out_of_scope("SURFACE_FORM", f"{shape} surfaces are not allowed by this challenge", here)
        if "clear_radius_mm" not in row:
            raise out_of_scope("SURFACE_FORM", "every surface needs a round clear aperture", here)
        surfaces.append(Surface(f"{member_id}/{row['surface_id']}", z0 + _number(row["vertex_z_mm"], here),
                                None if radius is None else _number(radius, here), _number(row["clear_radius_mm"], here),
                                None if row.get("edge_radius_mm") is None else _number(row["edge_radius_mm"], here)))
    for prev, nxt in zip(surfaces, surfaces[1:]):
        if not nxt.z_mm > prev.z_mm:
            raise invalid("SEQUENCE_ORDER", "surface vertices must increase along +Z", where)
    for surface in surfaces:
        reach = outline if surface.edge_radius_mm is None else surface.edge_radius_mm
        if surface.clear_radius_mm > reach or reach > outline + 1e-12:
            raise invalid("APERTURE_ORDER", "clear radius <= surface edge radius <= element outline is required", f"{where}/{surface.surface_id}")
        if surface.radius_mm is not None and abs(surface.radius_mm) <= reach:
            raise invalid("GEOMETRY_IMPOSSIBLE", "a spherical surface radius must exceed the radius it extends to", f"{where}/{surface.surface_id}")
    pieces = []
    for index, medium in enumerate(media):
        if medium in ("AIR", "VACUUM", "air"):
            raise out_of_scope("SEQUENCE_FORM", "A1 expects air gaps between members, not inside a surface sequence", where)
        if medium not in materials:
            raise invalid("MATERIAL_NOT_LISTED", f"medium {medium!r} is not an OSDES material declared in model_materials", where)
        front, back = surfaces[index], surfaces[index + 1]
        # The Engine's solid: a glass reaches the larger edge of its two bounding surfaces (a surface without its own
        # edge reaches the element outline).
        reach = max(outline if s.edge_radius_mm is None else s.edge_radius_mm for s in (front, back))
        pieces.append(Piece(f"{member_id}:G{index + 1}" if len(media) > 1 else member_id, member_id, medium,
                            front, back, reach, index > 0, index < len(media) - 1))
    return Element(member_id, tuple(surfaces), tuple(pieces), outline)


# The pinned Engine resolves neither hits closer than 1e-7 mm (``ray_min_advance_mm``) nor glass bodies closer than
# 1e-6 mm (it refuses those itself, OPTICAL_BODIES_TOUCH); the stop keeps the same clearance from every vertex.
STOP_VERTEX_CLEARANCE_MM = 1e-6
# A plate narrower than this cannot be told from no plate by the axial pupil-edge bisection (``illumination``).
MIN_STOP_PLATE_WIDTH_MM = 1e-3


def _check_layout(geometry: LensGeometry) -> None:
    for piece in geometry.pieces:
        if piece.center_thickness_mm <= 0 or piece.edge_thickness_mm <= 0:
            raise invalid("GEOMETRY_IMPOSSIBLE", f"glass piece {piece.piece_id} has a non-positive centre or edge thickness")
    for prev, nxt, axial, clearance in geometry.air_gaps():
        if axial <= 0 or clearance < 0:
            raise invalid("ELEMENTS_OVERLAP", f"elements {prev} and {nxt} overlap")
    last = max(p.axial_extent_mm[1] for p in geometry.pieces)
    if geometry.image_z_mm <= last:
        raise invalid("IMAGE_PLANE_INSIDE_LENS", "the image plane must lie behind the last glass surface")
    if geometry.stop.z_mm >= geometry.image_z_mm:
        raise invalid("STOP_BEHIND_IMAGE", "the aperture stop must lie in front of the image plane")
    stop = geometry.stop
    if stop.edge_radius_mm - stop.opening_radius_mm < MIN_STOP_PLATE_WIDTH_MM:
        raise invalid("STOP_PLATE_HAS_NO_WIDTH", f"the stop plate's edge radius must exceed its opening radius by at "
                      f"least {MIN_STOP_PLATE_WIDTH_MM} mm")
    for surface in (sf for element in geometry.elements for sf in element.surfaces):
        if abs(surface.z_mm - stop.z_mm) < STOP_VERTEX_CLEARANCE_MM:
            # The order in which light meets the stop and that surface would be undefined, or below the Engine's
            # resolution.
            raise invalid("STOP_ON_SURFACE_VERTEX", f"the stop plane at z = {stop.z_mm} mm lies within "
                          f"{STOP_VERTEX_CLEARANCE_MM} mm of the vertex of surface {surface.surface_id}; move it at "
                          f"least that far from the vertex")
    for piece in geometry.pieces:
        # Glass may surround the stop plate (a stop in the cup of a concave surface), but must not cross the stop
        # plane anywhere within the plate's radius.
        reach = min(stop.edge_radius_mm, piece.outline_radius_mm)
        rs = np.linspace(0.0, reach, 4097)
        inside = (piece.front.z_at(rs) <= stop.z_mm) & (stop.z_mm <= piece.back.z_at(rs))
        if inside.any():
            r = float(rs[np.argmax(inside)])
            raise invalid("STOP_PLATE_CROSSES_GLASS", f"glass piece {piece.piece_id} crosses the stop plane at "
                          f"z = {stop.z_mm} mm at radius {r:.6g} mm, within the stop plate's {stop.edge_radius_mm} mm")
