"""Seeded Monte Carlo tolerance yield (``tolerance_yield``).

Each build is the nominal lens with independent uniform errors on ``[-h, h]``, the half widths ``h`` taken from the
challenge's ``tolerance`` model:

* every curved surface radius is multiplied by ``1 + u`` (``radius_fraction``);
* every glass piece's centre thickness changes by ``u`` (``center_thickness_mm``); the surfaces behind it in its
  element move with it;
* every axial gap between consecutive members (elements and the stop, in axial order) changes by ``u``
  (``air_gap_mm``); the errors stack up, as in a barrel with spacers, and the first member and the image plane stay
  in place;
* every element is decentred in x and y (``element_decenter_mm``) and tilted about x and y (``element_tilt_arcmin``)
  about its own origin.

The draws for build ``k`` come from ``numpy.random.default_rng([seed, k])`` in a fixed order (members in axial order;
each member's preceding air gap first, then radii, thicknesses, decentre and tilt for an element).
A build does not depend on how many others run or in which process.

Criterion. OS Eval traces each build with the Engine's ``trace_system_pupil`` on a ``pupil_grid`` lattice launched
through the nominal entrance pupil (overfilled as in the nominal measurement), counting image light by the same
barrel model. Decentre and tilt break the rotational symmetry, so every off-axis challenge field is traced at four
azimuths (+y, +x, -y, -x). The polychromatic RMS spot of each field, about its weighted centroid, is then a function
of a common image-plane shift ``dz`` (each ray moves by ``dz * (du/dn, dv/dn)``). The focus compensator picks the
``dz`` in ``[-focus_compensator_mm, +focus_compensator_mm]`` that minimizes the largest field RMS (a convex problem,
solved by golden-section search). A build passes when that smallest largest RMS is at most ``criterion_max_um`` and
every field passes at least ``sampling.min_ray_fraction`` of the pupil. ``tolerance_yield`` is the passing share; the
detail gives the Wilson 95 % interval and every build's result.

A build whose errors make bodies overlap or touch, surfaces intersect or a member exceed the envelope
is a failed build (``BUILD_INTERFERENCE``). Any other build the Engine cannot
trace leaves the yield ``UNAVAILABLE`` (``BUILD_TRACE_FAILED``): a numerical failure never counts as a failed build.
"""

from __future__ import annotations

import copy
import math
from types import SimpleNamespace

import numpy as np

from . import engine, parallel
from .errors import EvalError
from .geometry import Surface
from .measures import unavailable, valid

AZIMUTHS_DEG = (0.0, 90.0, 180.0, 270.0)
_GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0
GOLDEN_STEPS = 60
ENVELOPE_MARGIN_MM = 1.0


# --- perturbation ------------------------------------------------------------------------------------------------

def _root(document: dict, model_id: str) -> dict:
    return next(m["model"] for m in document["optical_models"] if m["model_id"] == model_id)


def _members(document: dict, root_model: dict) -> list:
    """``(member, model, front_z, length)`` in axial order (``front_z`` in the lens frame)."""
    models = {m["model_id"]: m["model"] for m in document["optical_models"]}
    out = []
    for member in root_model["members"]:
        model = models[member["model_id"]]
        z = float(member["pose"].get("position_mm", (0.0, 0.0, 0.0))[2])
        if model["model_kind"] == "APERTURE_STOP":
            out.append((member, model, z + float(model.get("plane_z_mm", 0)), 0.0))
        else:
            vertices = [float(s["vertex_z_mm"]) for s in model["surfaces"]]
            out.append((member, model, z + vertices[0], vertices[-1] - vertices[0]))
    return sorted(out, key=lambda m: m[2])


def draw(rng, members: list, tol) -> list:
    """One build's errors, member by member in axial order."""
    def u(h):
        return float(rng.uniform(-h, h)) if h > 0 else 0.0
    tilt = math.radians(tol.element_tilt_arcmin / 60.0)
    errors = []
    for index, (member, model, _, _) in enumerate(members):
        e = {"member_id": member["member_id"], "gap_mm": u(tol.air_gap_mm) if index else 0.0}
        if model["model_kind"] == "SURFACE_SEQUENCE":
            e["radius_factor"] = [1.0 + u(tol.radius_fraction) if s.get("radius_mm") is not None else 1.0
                                  for s in model["surfaces"]]
            e["thickness_mm"] = [u(tol.center_thickness_mm) for _ in model["surfaces"][1:]]
            e["decenter_mm"] = [u(tol.element_decenter_mm), u(tol.element_decenter_mm)]
            e["tilt_rad"] = [u(tilt), u(tilt)]
        errors.append(e)
    return errors


def _quaternion(tilt_x: float, tilt_y: float) -> list:
    """Rotation about x by ``tilt_x`` then about y by ``tilt_y`` (radians), as ``[w, x, y, z]``."""
    cx, sx, cy, sy = math.cos(tilt_x / 2), math.sin(tilt_x / 2), math.cos(tilt_y / 2), math.sin(tilt_y / 2)
    return [cy * cx, cy * sx, sy * cx, -sy * sx]


def perturbed_document(document: dict, root_id: str, errors: list) -> tuple[dict, dict]:
    """Apply one build's errors to a copy of the evaluator's trace document; return it and each element's
    ``(decentre x, decentre y)`` by member id."""
    doc = copy.deepcopy(document)
    root = _root(doc, root_id)
    members = _members(doc, root)
    by_member = {e["member_id"]: e for e in errors}
    new_back = None
    centres = {}
    for member, model, front, length in members:
        e = by_member[member["member_id"]]
        new_length = length
        if model["model_kind"] == "SURFACE_SEQUENCE":
            shift = 0.0
            for k, surface in enumerate(model["surfaces"]):
                if k:
                    shift += e["thickness_mm"][k - 1]
                    surface["vertex_z_mm"] = repr(float(surface["vertex_z_mm"]) + shift)
                if surface.get("radius_mm") is not None:
                    surface["radius_mm"] = repr(float(surface["radius_mm"]) * e["radius_factor"][k])
            new_length = length + shift
        pose = member["pose"]
        position = list(pose.get("position_mm", (0.0, 0.0, 0.0)))
        if new_back is not None:
            gap = front - previous_back
            position[2] += (new_back + gap + e["gap_mm"]) - front
        new_front = front + (position[2] - float(pose.get("position_mm", (0.0, 0.0, 0.0))[2]))
        if "decenter_mm" in e:
            position[0], position[1] = e["decenter_mm"]
            pose["quaternion_wxyz"] = _quaternion(*e["tilt_rad"])
            centres[member["member_id"]] = tuple(e["decenter_mm"])
        pose["position_mm"] = position
        previous_back = front + length
        new_back = new_front + new_length
    envelope = root.get("envelope")
    if envelope:
        envelope["diameter_mm"] = repr(float(envelope["diameter_mm"]) + 2 * ENVELOPE_MARGIN_MM)
        envelope["z_min_mm"] = repr(float(envelope["z_min_mm"]) - ENVELOPE_MARGIN_MM)
        envelope["z_max_mm"] = repr(float(envelope["z_max_mm"]) + ENVELOPE_MARGIN_MM)
    return doc, centres


# --- criterion ---------------------------------------------------------------------------------------------------

def build_fields(conditions) -> list:
    """The traced field set: the axis, and every off-axis field at the four azimuths."""
    fields = []
    for f in conditions.fields:
        if f.angle_deg == 0:
            fields.append(SimpleNamespace(field_id=f.field_id, angle_deg=0.0, azimuth_deg=0.0))
        else:
            for a in AZIMUTHS_DEG:
                fields.append(SimpleNamespace(field_id=f"{f.field_id}_A{int(a)}", angle_deg=f.angle_deg, azimuth_deg=a))
    return fields


def build_sources(conditions, fields, z_mm: float, pupil_z_mm: float) -> list:
    total = sum(w.weight for w in conditions.wavelengths)
    lines = [(w.wavelength_nm, 0.001 * w.weight / total) for w in conditions.wavelengths]
    out = []
    for f in fields:
        s, a = math.sin(math.radians(f.angle_deg)), math.radians(f.azimuth_deg)
        direction = (s * math.sin(a), s * math.cos(a), math.cos(math.radians(f.angle_deg)))
        source = engine._source(engine.source_id(f), direction, lines, z_mm)
        reach = (pupil_z_mm - z_mm) / direction[2]
        source["nominal_pose"]["position_mm"] = [-direction[0] * reach, -direction[1] * reach, z_mm]
        out.append(source)
    return out


def _focus_terms(trace, weights: dict) -> tuple | None:
    """``(a, b, c)`` with weighted mean-square spot radius ``a + 2 b dz + c dz^2`` (mm^2), or None without rays."""
    pos, slope, wts = [], [], []
    for wave, mask in trace.arrived.items():
        if not mask.any():
            continue
        d = trace.direction[wave][mask]
        pos.append(trace.position[wave][mask])
        slope.append(d[:, :2] / d[:, 2:3])
        wts.append(np.full(int(mask.sum()), weights[wave]))
    if not pos:
        return None
    p, t, w = np.vstack(pos), np.vstack(slope), np.concatenate(wts)
    w = w / w.sum()
    p = p - (w[:, None] * p).sum(axis=0)
    t = t - (w[:, None] * t).sum(axis=0)
    return (float((w * (p * p).sum(axis=1)).sum()), float((w * (p * t).sum(axis=1)).sum()),
            float((w * (t * t).sum(axis=1)).sum()))


def best_focus(terms: list, limit: float) -> tuple[float, float]:
    """``(dz, largest RMS in um)`` minimizing the largest RMS over ``dz`` in ``[-limit, limit]``."""
    def worst(dz):
        return max(math.sqrt(max(a + 2 * b * dz + c * dz * dz, 0.0)) for a, b, c in terms)
    lo, hi = -limit, limit
    if limit > 0:
        x1, x2 = hi - _GOLDEN * (hi - lo), lo + _GOLDEN * (hi - lo)
        f1, f2 = worst(x1), worst(x2)
        for _ in range(GOLDEN_STEPS):
            if f1 <= f2:
                hi, x2, f2 = x2, x1, f1
                x1 = hi - _GOLDEN * (hi - lo)
                f1 = worst(x1)
            else:
                lo, x1, f1 = x1, x2, f2
                x2 = lo + _GOLDEN * (hi - lo)
                f2 = worst(x2)
    candidates = [0.0, -limit, limit, 0.5 * (lo + hi)]
    dz = min(candidates, key=lambda z: (worst(z), abs(z)))
    return dz, 1000.0 * worst(dz)


def evaluate_build(doc: dict, route, fields, coordinates, challenge) -> dict:
    conditions, tol = challenge.conditions, challenge.tolerance
    weights = {w.wavelength_nm: w.weight for w in conditions.wavelengths}
    primary = conditions.primary_wavelength_nm
    inside = int(np.count_nonzero(np.hypot(coordinates[:, 0], coordinates[:, 1]) <= 1 + 1e-12))
    step = 2.0 / (tol.pupil_grid - 1)
    terms, short = [], []
    for f in fields:
        trace = engine.trace_field(doc, f, coordinates, step, None, route)
        if np.count_nonzero(trace.arrived[primary]) < challenge.sampling.min_ray_fraction * inside:
            short.append(f.field_id)
            continue
        terms.append(_focus_terms(trace, weights))
    if short:
        return {"passed": False, "reason": "INSUFFICIENT_RAYS", "fields": short}
    dz, rms = best_focus(terms, tol.focus_compensator_mm)
    return {"passed": rms <= tol.criterion_max_um, "rms_um": rms, "focus_mm": dz}


# --- driver ------------------------------------------------------------------------------------------------------

def _wilson(passed: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = passed / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def _build_route(doc: dict, root_id: str, required) -> engine.Route:
    """Test skipped surfaces in the actual rim planes of the perturbed members."""
    lens = next(c for c in doc["components"] if c.get("optical_role") == "lens")
    lens_z = lens["nominal_pose"]["position_mm"][2]
    outlines = {}
    for member, model, _, _ in _members(doc, _root(doc, root_id)):
        prefix = f"{lens['instance_id']}/{member['member_id']}-"
        pose = member["pose"]
        x, y, z = pose["position_mm"]
        if model["model_kind"] == "APERTURE_STOP":
            outlines[prefix + "stop"] = (lens_z + z + float(model.get("plane_z_mm", 0)),
                                          float(model["opening_radius_mm"]))
            continue
        w, i, j, k = pose["quaternion_wxyz"]
        normal = (2 * (i * k + w * j), 2 * (j * k - w * i), 1 - 2 * (i * i + j * j))
        outline = float(model["edge_radius_mm"])
        for row in model["surfaces"]:
            edge = float(row["edge_radius_mm"]) if row.get("edge_radius_mm") is not None else outline
            radius = float(row["radius_mm"]) if row.get("radius_mm") is not None else None
            if radius is not None and abs(radius) < edge:
                # An impossible cap has no rim plane. Let the Engine diagnose the build.
                continue
            surface = Surface(row["surface_id"], float(row["vertex_z_mm"]), radius,
                              float(row["clear_radius_mm"]), edge)
            rim = float(surface.z_at(outline))
            outlines[prefix + row["surface_id"]] = (lens_z + z + rim * normal[2], outline,
                                                     x + rim * normal[0], y + rim * normal[1], *normal)
    return engine.Route(required, outlines)


def _run_build(s: dict, index: int) -> dict:
    if index < 0:
        doc, route = s["document"], s["route"]
    else:
        errors = draw(np.random.default_rng([s["seed"], index]), s["members"], s["challenge"].tolerance)
        doc, _ = perturbed_document(s["document"], s["root_id"], errors)
        route = _build_route(doc, s["root_id"], s["route"])
    try:
        result = evaluate_build(doc, route, s["fields"], s["coordinates"], s["challenge"])
    except EvalError as exc:
        if exc.code == "BODIES_INTERFERE" and index >= 0:
            result = {"passed": False, "reason": "BUILD_INTERFERENCE", "message": str(exc)}
        else:
            result = {"passed": None, "reason": "BUILD_TRACE_FAILED", "message": str(exc)}
    result["build"] = index
    return result


def tolerance_metrics(submission, challenge, first) -> dict:
    tol = challenge.tolerance
    document = engine.trace_document(submission, challenge, (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm))
    fields = build_fields(challenge.conditions)
    front = min([p.axial_extent_mm[0] for p in submission.geometry.pieces] + [submission.geometry.stop.z_mm])
    document["components"] = [c for c in document["components"] if c.get("optical_role") != "source"] + build_sources(
        challenge.conditions, fields, front - engine.SOURCE_SETBACK_MM, first.entrance_pupil_z_mm)
    state = {"document": document, "root_id": submission.lens_model_id, "seed": tol.seed, "challenge": challenge,
             "members": _members(document, _root(document, submission.lens_model_id)), "fields": fields,
             "route": engine.required_lineage(submission),
             "coordinates": engine.pupil_grid(tol.pupil_grid, challenge.sampling.pupil_overfill)}
    results = parallel.run(_run_build, [-1] + list(range(tol.samples)), state)
    nominal, builds = results[0], results[1:]
    failed = [b for b in builds if b["passed"] is None]
    if failed or nominal["passed"] is None:
        first_failure = (failed or [nominal])[0]
        return {"tolerance_yield": unavailable("tolerance_yield", "BUILD_TRACE_FAILED",
                                               build=first_failure["build"], message=first_failure.get("message"))}
    passed = sum(1 for b in builds if b["passed"])
    low, high = _wilson(passed, len(builds))
    detail = {"samples": len(builds), "passed": passed, "wilson_95": [low, high], "seed": tol.seed,
              "interfering": sum(1 for b in builds if b.get("reason") == "BUILD_INTERFERENCE"),
              "criterion_max_um": tol.criterion_max_um, "nominal": nominal, "builds": builds}
    return {"tolerance_yield": valid("tolerance_yield", passed / len(builds), **detail)}
