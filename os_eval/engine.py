"""The evaluator's own trace document and the Engine calls made on it.

OS Eval never hands a submitted Project to the Engine as it is. ``trace_document`` builds a new Project from the
checked submission alone:

* the lens component (instance id, declared model and axial position only; no retained degrees of freedom);
* the optical models reachable from the lens model;
* for every glass the lens uses, the OSDES table's ``model_material`` row verbatim (the submitted row was checked to be
  physically identical);
* the challenge's environment;
* per challenge field, a collimated evaluation source with the challenge's spectral lines and weights, in the design
  YZ plane at the field angle and placed in front of the lens, plus three primary-wavelength sources, one in the same
  direction (``P``) and two whose direction cosines L and M are larger by ``JACOBIAN_STEP`` (``DL``, ``DM``): they give
  the pupil edge and the local Jacobian of the object-direction to image-point map that relative illumination and
  distortion need;
* one image plane at the submitted image-plane position, non-absorbing and with an aperture far larger than the image;
* the entrance pupil as ``ENTRANCE_PUPIL_DIAMETER``, resolved once from the physical stop of the nominal design with
  the Engine's ``FLOAT_BY_STOP`` analysis at the primary wavelength.

``trace_field`` then traces a square grid of normalized entrance-pupil coordinates with the Engine's public
``os_optics.local.trace_system_pupil``. The grid overfills the paraxial pupil (``sampling.pupil_overfill``), so the
stop opening and element apertures, not the launch grid, decide which rays pass: vignetting and pupil aberration are
real traced effects. The Engine refracts every ray exactly through every surface with the table's dispersion laws.
OSDES models a lens barrel: a ray counts only if it passed the stop opening and refracted at every lens surface in
order; light that reaches the image around the stop plate or an element's outline is stray light, recorded apart.
The compound's members are sorted by axial position, so the listed order cannot change the pupil.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

import numpy as np

from .errors import failed

IMAGE_PLANE_RADIUS_MM = 1000.0
SOURCE_SETBACK_MM = 5.0
_STOP_SURFACE = "stop"


#: Direction-cosine step of the perturbed field sources that measure the local imaging Jacobian.
JACOBIAN_STEP = 1e-4


def _quaternion_to(direction) -> list:
    """Unit quaternion (w, x, y, z) turning local +Z onto ``direction`` by the shortest rotation."""
    L, M, N = direction
    axis = (-M, L, 0.0)                       # z x d
    s = math.hypot(L, M)
    if s == 0:
        return [1.0, 0.0, 0.0, 0.0]
    angle = math.atan2(s, N)
    k = math.sin(angle / 2) / s
    return [math.cos(angle / 2), axis[0] * k, axis[1] * k, 0.0]


def field_direction(angle_deg: float, dl: float = 0.0, dm: float = 0.0) -> tuple:
    """Object-space direction cosines (L, M, N) of a field in the design YZ plane, optionally perturbed."""
    L, M = dl, math.sin(math.radians(angle_deg)) + dm
    return (L, M, math.sqrt(1.0 - L * L - M * M))


def _source(instance_id: str, direction, lines, z_mm: float) -> dict:
    # A 1 mm waist at the source makes the Engine's "beam radii" (imaging launch radius) millimetres.
    model = {"model_kind": "GAUSSIAN_BEAM", "m2": 1.0, "waist_radius_mm": 1.0, "waist_position_mm": 0.0,
             "polarization": {"kind": "LINEAR", "angle_deg": 0.0}}
    if len(lines) > 1:
        model["spectral_lines"] = [{"wavelength_nm": w, "power_w": p} for w, p in lines]
    else:
        model["wavelength_nm"], model["power_w"] = lines[0]
    return {"custom_part": {"custom_part_key": instance_id, "description": "OS Eval evaluation source"},
            "instance_id": instance_id, "optical_role": "source",
            "nominal_pose": {"position_mm": [0.0, 0.0, z_mm], "quaternion_wxyz": _quaternion_to(direction)},
            "retained_dofs": [], "selected_parameters": [], "source_model": model}


def _sources(conditions, z_mm: float, pupil_z_mm: float | None) -> list:
    """Evaluation sources on the plane ``z_mm``, each on the line through the entrance-pupil centre (when known), so the
    Engine's imaging launch disc is centred on the pupil."""
    total = sum(w.weight for w in conditions.wavelengths)
    lines = [(w.wavelength_nm, 0.001 * w.weight / total) for w in conditions.wavelengths]
    primary = [(conditions.primary_wavelength_nm, 0.001)]
    out = []
    for field in conditions.fields:
        for tag, direction, spectrum in ((None, field_direction(field.angle_deg), lines),
                                         ("P", field_direction(field.angle_deg), primary),
                                         ("DL", field_direction(field.angle_deg, dl=JACOBIAN_STEP), primary),
                                         ("DM", field_direction(field.angle_deg, dm=JACOBIAN_STEP), primary)):
            source = _source(source_id(field, tag), direction, spectrum, z_mm)
            if pupil_z_mm is not None:
                reach = (pupil_z_mm - z_mm) / direction[2]
                source["nominal_pose"]["position_mm"] = [-direction[0] * reach, -direction[1] * reach, z_mm]
            out.append(source)
    return out


def _member_front_z(member: dict, models: dict) -> float:
    model = models[member["model_id"]]["model"]
    z = float(member["pose"].get("position_mm", (0.0, 0.0, 0.0))[2])     # intake's default for a missing position
    if model["model_kind"] == "APERTURE_STOP":
        return z + float(model.get("plane_z_mm", 0))
    return z + float(model["surfaces"][0]["vertex_z_mm"])


def _reachable_models(document: dict, root_id: str) -> list:
    """The lens model and its members, with the root compound's members in the order light meets them.

    The Engine's stop projection reads a compound's members in their listed order; sorting them by axial position here
    makes the entrance pupil independent of how the entrant listed them."""
    models = {m["model_id"]: m for m in document["optical_models"]}
    keep, todo = [], [root_id]
    while todo:
        model_id = todo.pop(0)
        if model_id in {m["model_id"] for m in keep}:
            continue
        entry = {k: copy.deepcopy(v) for k, v in models[model_id].items() if k in ("model_id", "display_name", "model")}
        members = entry["model"].get("members")
        if members:
            members.sort(key=lambda m: _member_front_z(m, models))
        keep.append(entry)
        todo.extend(member["model_id"] for member in entry["model"].get("members", []))
    return keep


_FAILING_STATUSES = ("FAIL", "UNKNOWN", "OUT_OF_MODEL_SCOPE")


class Route(tuple):
    """The required events in order (a tuple of ``"<surface id>:<event>"``). ``outlines`` gives, per surface id,
    ``(z of the plane to test, radius)``, optionally followed by centre x, y and the unit plane normal: a lens
    surface's rim plane and its element's outline radius, and the stop's plane and opening radius. Set by
    ``required_lineage``."""

    def __new__(cls, events, outlines=None):
        route = super().__new__(cls, events)
        route.outlines = dict(outlines or {})
        return route


def _passed_outside(path: dict, surface_id: str, outlines: dict) -> bool:
    """True when the path crossed the test plane of ``surface_id`` at or beyond its radius."""
    if surface_id not in outlines:
        return False
    plane_z, radius, *pose = outlines[surface_id]
    centre = (*pose[:2], plane_z) if pose else (0.0, 0.0, plane_z)
    normal = pose[2:] or (0.0, 0.0, 1.0)
    for seg in path.get("segments", ()):
        a, b = seg.get("start_mm"), seg.get("end_mm")
        if a is None or b is None:
            continue
        da, db = (sum(n * (x - c) for n, x, c in zip(normal, point, centre)) for point in (a, b))
        if da * db > 0 or da == db:
            continue
        t = da / (da - db)
        crossing = [x + t * (y - x) for x, y in zip(a, b)]
        if math.dist(crossing, centre) >= radius * (1.0 - 1e-9):
            return True
    return False


def _on_route(path: dict, required: tuple) -> bool:
    """False only for a path shown to have left the image-forming route: of the required surfaces before the one
    where it ended, it skipped some (in whatever order it met the others), and crossed the test plane of a skipped one
    outside its radius (around the stop plate or an element outline). Light that meets a surface before a nested
    stop has an out-of-order lineage and is judged the same way."""
    surfaces = [e.split(":", 1)[0] for e in required]
    end = path.get("termination_surface_id")
    if end not in surfaces:
        return True                       # ended off the route entirely: not shown to be stray
    met = {e.split(":", 1)[0] for e in path.get("lineage", ()) if e in required}
    skipped = [sid for sid in surfaces[: surfaces.index(end)] if sid not in met]
    if not skipped:
        return True                       # it met every surface before the one where it failed
    outlines = getattr(required, "outlines", {})
    return not any(_passed_outside(path, sid, outlines) for sid in skipped)


def stop_surface_id(submission) -> str:
    return f"{submission.lens_instance_id}/{submission.geometry.stop.stop_id}-{_STOP_SURFACE}"


def required_lineage(submission) -> Route:
    """Engine surface ids every image-forming ray must pass, in order: the stop and every lens surface."""
    lens = submission.lens_instance_id
    events = [(submission.geometry.stop.z_mm, f"{stop_surface_id(submission)}:aperture_stop")]
    outlines = {}
    for element in submission.geometry.elements:
        for surface in element.surfaces:
            member, row = surface.surface_id.split("/", 1)
            sid = f"{lens}/{member}-{row}"
            events.append((surface.z_mm, f"{sid}:refract"))
            outlines[sid] = (float(surface.z_at(element.outline_radius_mm)), element.outline_radius_mm)
    stop = submission.geometry.stop
    outlines[stop_surface_id(submission)] = (stop.z_mm, stop.opening_radius_mm)
    return Route((name for _, name in sorted(events)), outlines)


def trace_document(submission, challenge, entrance_pupil=None) -> dict:
    """A fresh Engine Project for the checked submission under the challenge conditions.

    ``entrance_pupil``: ``(z_mm, diameter_mm)``; omitted, the document declares ``FLOAT_BY_STOP`` on the lens stop."""
    conditions = challenge.conditions
    geometry = submission.geometry
    front = min([p.axial_extent_mm[0] for p in geometry.pieces] + [geometry.stop.z_mm])
    lens_z = float(_lens_z(submission))
    document = {
        "schema": "opensci.project", "project_schema_version": "2.0", "design_intent": "OPTICAL_SYSTEM",
        "environment": {"air_model": "EDLEN_1953_OPTICSTUDIO", "pressure_pa": repr(float(conditions.pressure_pa)),
                        "temperature_c": repr(float(conditions.temperature_c))},
        "components": [{"custom_part": {"custom_part_key": "OSEVAL-LENS", "description": "evaluated lens"},
                        "instance_id": submission.lens_instance_id, "optical_role": "lens",
                        "optical_model_id": submission.lens_model_id,
                        "nominal_pose": {"position_mm": [0.0, 0.0, lens_z], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0]},
                        "retained_dofs": [], "selected_parameters": []}]
        + _sources(conditions, front - SOURCE_SETBACK_MM, None if entrance_pupil is None else entrance_pupil[0]),
        "optical_models": _reachable_models(submission.document, submission.lens_model_id),
        "model_materials": [dict(copy.deepcopy(e.model_material), display_name=e.material_id)
                            for e in sorted(submission.materials.values(), key=lambda e: e.material_id)],
        "observations": [{"observation_id": "image", "absorbing": False, "medium": "air",
                          "aperture": {"shape": "circle", "radius_mm": IMAGE_PLANE_RADIUS_MM},
                          "pose": {"position_mm": [0.0, 0.0, geometry.image_z_mm], "quaternion_wxyz": [1.0, 0.0, 0.0, 0.0]}}],
        "targets": [],
    }
    primary = conditions.primary_wavelength_nm
    if entrance_pupil is None:
        document["system_aperture"] = {"kind": "FLOAT_BY_STOP", "object_conjugate": "INFINITE", "primary_wavelength_nm": primary,
                                       "stop_surface_id": f"{submission.lens_instance_id}/{geometry.stop.stop_id}-{_STOP_SURFACE}"}
    else:
        z, diameter = entrance_pupil
        document["system_aperture"] = {"kind": "ENTRANCE_PUPIL_DIAMETER", "object_conjugate": "INFINITE",
                                       "primary_wavelength_nm": primary, "value": diameter, "entrance_pupil_z_mm": z}
    return document


def _lens_z(submission) -> float:
    lens = next(c for c in submission.document["components"] if c.get("instance_id") == submission.lens_instance_id)
    return float((lens.get("nominal_pose") or {}).get("position_mm", [0, 0, 0])[2])


def source_id(field, perturbation: str | None = None) -> str:
    return f"OSEVAL-{field.field_id}" + (f"-{perturbation}" if perturbation else "")


@dataclass(frozen=True)
class FirstOrder:
    efl_mm: float
    entrance_pupil_z_mm: float
    entrance_pupil_diameter_mm: float

    @property
    def f_number(self) -> float:
        return abs(self.efl_mm) / self.entrance_pupil_diameter_mm


def first_order(submission, challenge) -> FirstOrder:
    """Paraxial EFL and the entrance pupil of the physical stop at the primary wavelength."""
    from os_optics.local import paraxial_analysis, system_aperture_analysis
    document = trace_document(submission, challenge)
    primary = challenge.conditions.primary_wavelength_nm
    try:
        pupil = system_aperture_analysis(document, source_id=source_id(challenge.conditions.fields[0]))
        reply = paraxial_analysis(document, {"components": [submission.lens_instance_id], "wavelength_nm": primary})
    except Exception as exc:
        raise failed("ENGINE_FIRST_ORDER", f"the Engine's first-order analysis failed: {exc}") from None
    efl = reply["system"]["efl_mm"]
    if efl is None or not math.isfinite(efl) or efl == 0:
        raise failed("NO_FOCAL_LENGTH", "the lens has no finite effective focal length at the primary wavelength")
    return FirstOrder(float(efl), float(pupil["entrance_pupil_z_mm"]), float(pupil["entrance_pupil_diameter_mm"]))


def pupil_grid(points_across: int, overfill: float) -> np.ndarray:
    """Normalized pupil coordinates of a square grid with spacing ``2 / (points_across - 1)`` within radius ``overfill``.

    The grid contains the origin (the chief ray) and is symmetric under x -> -x and y -> -y."""
    step = 2.0 / (points_across - 1)
    half = int(math.floor(overfill / step + 1e-12))
    ticks = np.arange(-half, half + 1) * step
    x, y = np.meshgrid(ticks, ticks, indexing="xy")
    keep = x * x + y * y <= overfill * overfill * (1 + 1e-12)
    return np.column_stack((x[keep], y[keep]))


@dataclass
class FieldTrace:
    """The rays of one field that reached the image plane, by wavelength."""
    field_id: str
    angle_deg: float
    coordinates: np.ndarray                 # (n, 2) launched normalized pupil coordinates
    step: float                             # grid spacing in normalized pupil units
    arrived: dict                           # wavelength -> boolean mask (n,)
    position: dict                          # wavelength -> (n, 2) image-plane (u, v) in mm (NaN where blocked)
    direction: dict                         # wavelength -> (n, 3) direction cosines (u, v, n) (NaN where blocked)
    issues: list
    bypass: dict                            # wavelength -> mask of rays that reach the image around the lens or stop
    clipped_at: dict = None                 # wavelength -> (n,) object array: surface that clipped the ray, or None
    root_lineage: dict = None               # wavelength -> (n,) object array: events of the ray's root path


INTERFERENCE_CODES = frozenset({"OPTICAL_BODIES_OVERLAP", "OPTICAL_BODIES_TOUCH",
                                "SURFACES_INTERSECT", "MEMBER_OUTSIDE_ENVELOPE"})


def trace_field(document: dict, field, coordinates: np.ndarray, step: float, perturbation: str | None = None,
                required: tuple = ()) -> FieldTrace:
    """Trace the pupil grid of one field source. A crossing counts as image light only when its path met every event
    of ``required`` in that order (the stop opening and every lens surface): light that passes around the stop plate or
    an element's outline is stray light a lens barrel would absorb, and is recorded in ``bypass`` instead."""
    from os_optics.local import trace_system_pupil
    try:
        reply = trace_system_pupil(document, source_id=source_id(field, perturbation), pupil_coordinates=coordinates.tolist())
    except Exception as exc:
        codes = {getattr(p.code, "value", str(p.code)) for p in getattr(exc, "problems", None) or ()}
        if codes & INTERFERENCE_CODES:
            raise failed("BODIES_INTERFERE", f"the Engine refused field {field.field_id} because of "
                         f"unbuildable geometry: {exc}") from None
        raise failed("ENGINE_TRACE", f"the Engine's pupil trace of field {field.field_id} failed: {exc}") from None
    n = len(coordinates)
    index = {tuple(c): k for k, c in enumerate(np.round(coordinates, 12).tolist())}
    arrived, position, direction, bypass, clipped_at, root_lineage = {}, {}, {}, {}, {}, {}
    on_route_mismatch = []
    for ray in reply["rays"]:
        wave = float(ray["wavelength_nm"])
        if wave not in position:
            arrived[wave] = np.zeros(n, dtype=bool)
            bypass[wave] = np.zeros(n, dtype=bool)
            position[wave] = np.full((n, 2), np.nan)
            direction[wave] = np.full((n, 3), np.nan)
            clipped_at[wave] = np.full(n, None, dtype=object)
            root_lineage[wave] = np.full(n, None, dtype=object)
        k = index[tuple(np.round(ray["pupil_coordinate"], 12).tolist())]
        # Only root paths are judged: A1 traces have no child paths (GHOST_REFLECTIONS_NOT_TRACED, no ray splitting).
        root = next((p for p in ray["paths"] if p.get("parent_path_id") is None), None)
        if root is not None:
            root_lineage[wave][k] = tuple(root.get("lineage", ()))
            if root.get("termination") == "CLIPPED":
                clipped_at[wave][k] = root.get("termination_surface_id")
            elif root.get("termination") == "MEDIUM_MISMATCH" and _on_route(root, required):
                on_route_mismatch.append(k)
        crossings = [o for o in ray["observations"] if o["observation_id"] == "image" and o["counted"]]
        if len(crossings) > 1:
            raise failed("MULTIPLE_CROSSINGS", f"a ray of field {field.field_id} crosses the image plane twice")
        if crossings:
            o = crossings[0]
            lineage = next((p["lineage"] for p in ray["paths"] if p["path_id"] == o["path_id"]), [])
            if [e for e in lineage if e in required] != list(required):
                bypass[wave][k] = True
                continue
            arrived[wave][k] = True
            position[wave][k] = (o["u_mm"], o["v_mm"])
            direction[wave][k] = (o["direction_u"], o["direction_v"], o["direction_n"])
    # Engine statuses: PASS, WARNING, FAIL, UNKNOWN, NOT_APPLICABLE, OUT_OF_MODEL_SCOPE. A MAX_PATHS warning means
    # some light was not traced, so those rays would read as blocked: it fails the evaluation too.
    # Only a FAIL-status MEDIUM_MISMATCH (a ray ending in the wrong medium) is in question here; a WARNING of that code
    # is not a failing status in any case.
    # The Engine has no element edge wall: a ray that passes outside an element's outline and meets a later surface
    # of it from outside ends with MEDIUM_MISMATCH. A barrel would absorb it, so it is blocked light, not a failure,
    # unless the ray was on the image-forming route (``_on_route``).
    errors = [i for i in reply.get("issues", [])
              if (i.get("status") in _FAILING_STATUSES or i.get("code") == "MAX_PATHS")
              and not (i.get("code") == "MEDIUM_MISMATCH" and not on_route_mismatch)]
    if errors:
        raise failed("ENGINE_TRACE_ISSUE", f"field {field.field_id}: {errors[0].get('code')}: {errors[0].get('message')}")
    return FieldTrace(field.field_id, field.angle_deg, coordinates, step, arrived, position, direction, reply.get("issues", []),
                      bypass, clipped_at, root_lineage)
