"""Polychromatic diffraction MTF from the Engine's own imaging analysis.

OS Eval does not approximate diffraction itself. For each challenge field it asks the pinned Engine for its
``IMAGING`` analysis (``RunResults.imaging``) of the evaluator's trace document with only the field sources: per
spectral line, a square grid of rays overfilling the stop is traced again, and the point spread function on the plane
normal to the image-space axis through the line's reference point is the Debye integral over the rays (each ray's
solid angle and optical path difference included). The Engine checks the pupil sampling (``PUPIL_UNDERSAMPLED``), the
map window (``PSF_WINDOW_TOO_SMALL``) and repeats every quantity with twice the rays per axis (``convergence``).

Polychromatic combination. On development Engines exposing common-frame complex OTFs,
combine their fine-grid lines directly: the Engine can evaluate pupil pairs beyond a finite PSF map.
On pinned Engine 0.18 the Engine states one MTF per line, without its phase. OS Eval takes each line's normalized
PSF map ``P_lambda(a, b)`` (``a`` tangential, ``b`` sagittal, unit integral over the whole plane), forms its complex
line-spread transforms ``O_lambda,T(f) = sum_a [sum_b P] exp(-2 pi i f a) p^2`` (and the same along ``b``), exactly
as the Engine forms its MTF, and adds the lines on a common origin::

    OTF_T(f) = sum_lambda w_lambda O_lambda,T(f) exp(-2 pi i f Delta_lambda,T) / sum_lambda w_lambda

``Delta_lambda,T`` is the line's reference point minus the primary line's, projected on the primary line's tangential
axis, so lateral colour lowers the polychromatic MTF. ``w_lambda`` is the challenge weight times the share of the
line's pupil grid rays that reach the image (``optics.FieldResult``). The PSF and MTF lie on the plane normal to the
field's image-space axis (the Engine's convention), which differs from the image plane by the cosine of the chief-ray
angle: at most 0.35 % on the A1 fixtures (chief-ray angles up to 4.8 degrees), to be revisited for wide-field
challenges. Likewise the Engine's launch disc
lies in the plane normal to the source beam, so in OS Eval's pupil coordinates (the z-plane of the entrance pupil) it
reaches ``1 / cos(theta)`` further tangentially: 0.14 % at 3 degrees, covered by the overfill. Its radius is stated in
beam radii, which are millimetres because every evaluation source has a 1 mm waist at its own position
(``engine._source``). ``MTF = |OTF|``. Where a line's Engine MTF is not
``KNOWN`` or not converged, the field's MTF is UNAVAILABLE with the Engine's reason; nothing replaces it.
"""

from __future__ import annotations

import copy
import math
import tempfile

import numpy as np

from . import engine, parallel
from .errors import failed

MAX_RETRIES = 2
_RETRY_REASONS = ("PSF_WINDOW_TOO_SMALL", "PUPIL_UNDERSAMPLED", "NOT_CONVERGED")


def _imaging_document(document: dict, field) -> dict:
    doc = copy.deepcopy(document)
    doc["components"] = [c for c in doc["components"]
                         if c["optical_role"] != "source" or c["instance_id"] == engine.source_id(field)]
    doc.pop("system_aperture", None)
    doc["compute_budget"] = {"max_trace_steps": 200000, "max_paths": 8192}
    return doc


def _run(document: dict, request: dict) -> dict:
    from os_optics.contracts.imaging import ImagingRequestV1
    from os_optics.local import run_optical_project
    from os_optics.results import load_run
    with tempfile.TemporaryDirectory() as tmp:
        try:
            run_optical_project(document, output_dir=tmp)
            if "polychromatic" in ImagingRequestV1.model_fields:
                request = dict(request, polychromatic=True)
            analysis = load_run(tmp).imaging("image", request)
        except Exception as exc:
            raise failed("ENGINE_IMAGING", f"the Engine's imaging analysis failed: {exc}") from None
    data = analysis.model_dump(mode="json")
    if request.get("polychromatic"):
        data["common_frame_requested"] = True
    return data


def _line_status(analysis: dict) -> dict:
    """(source id, wavelength) -> (ok, reason) for the line's tangential and sagittal MTF."""
    status = {}
    for q in analysis["quantities"]:
        name = q["quantity_id"].split(".", 1)[-1]
        if q["scope"].get("wavelength_nm") is None:
            continue
        if name not in ("mtf_tangential", "mtf_sagittal"):
            continue
        key = (q["scope"]["source_id"], float(q["scope"]["wavelength_nm"]))
        conv = q.get("convergence") or {}
        # The Engine states a convergence record for every KNOWN imaging quantity; a missing one is not converged.
        ok = q["state"] == "KNOWN" and conv.get("converged") is True
        reason = None if ok else (q.get("reason") or ("NOT_CONVERGED" if q["state"] == "KNOWN" else q["state"]))
        prev = status.get(key, (True, None))
        status[key] = (prev[0] and ok, prev[1] or reason)
    return status


def _line_prefixes(analysis: dict) -> dict:
    out = {}
    for key, value in analysis["arrays"].items():
        if key.endswith(".rays") and not key.endswith("#poly.rays") and isinstance(value, dict):
            prefix = key[: -len("rays")]
            source = prefix.split("#", 1)[0]
            out[prefix] = source
    return out


def polychromatic_mtf(document: dict, challenge, field_results, entrance_pupil_radius_mm: float) -> tuple[dict, dict]:
    """Return ``(per-field {T, S, lines} or {reason}, settings)``, one Engine imaging run per field.

    The launch disc covers the whole overfilled pupil grid. The Engine's imaging analysis follows one image-forming
    route per source and wavelength, so light around the stop plate or an element outline does not enter it
    (``tests/test_measure.py`` checks that shrinking the stop plate leaves its MTF unchanged). Fields run in parallel
    processes (``parallel``)."""
    conditions = challenge.conditions
    state = {"document": document, "challenge": challenge, "radius_mm": entrance_pupil_radius_mm}
    todo = [(field, result) for field, result in zip(conditions.fields, field_results) if "image" not in result.reasons]
    out, settings = {}, {}
    for field, (entry, setting) in zip([f for f, _ in todo], parallel.run(_field_mtf, todo, state)):
        out[field.field_id] = entry
        settings[field.field_id] = setting
    return out, settings


def _field_mtf(state: dict, item) -> tuple[dict, dict]:
    """One field's polychromatic MTF entry and its imaging settings."""
    field, result = item
    document, challenge, entrance_pupil_radius_mm = state["document"], state["challenge"], state["radius_mm"]
    sampling = challenge.sampling
    conditions = challenge.conditions
    longest = max(w.wavelength_nm for w in conditions.wavelengths) * 1e-3   # um
    weights = {w.wavelength_nm: w.weight for w in conditions.wavelengths}
    primary = conditions.primary_wavelength_nm
    frequencies = list(sampling.mtf_frequencies_cyc_per_mm)
    freqs = np.array(frequencies, dtype=float)
    radius = sampling.pupil_overfill
    airy = 1.22 * longest / max(result.image_na or 0.0, 1e-3)
    half_um = float(math.ceil(max(8.0 * airy, 1.5 * ((result.spot_reach_um or 0.0) + (result.lateral_color_um or 0.0)))))
    launch_grid = sampling.imaging_launch_grid
    doc = _imaging_document(document, field)
    for attempt in range(MAX_RETRIES + 1):
        request = {"frequencies_cyc_per_mm": frequencies, "launch_grid": launch_grid, "psf_samples": sampling.psf_samples,
                   "psf_half_width_um": half_um, "include_psf_map": True,
                   "launch_radius_beam_radii": entrance_pupil_radius_mm * radius}
        analysis = _run(doc, request)
        status = _line_status(analysis)
        reasons = {r for ok, r in status.values() if not ok}
        if attempt == MAX_RETRIES or not reasons & set(_RETRY_REASONS):
            break
        if "PSF_WINDOW_TOO_SMALL" in reasons:
            half_um *= 2
        if reasons & {"PUPIL_UNDERSAMPLED", "NOT_CONVERGED"}:
            launch_grid = min(256, launch_grid * 2)
    setting = {"launch_grid": launch_grid, "psf_samples": sampling.psf_samples,
               "psf_half_width_um": half_um, "launch_radius_pupil_radii": radius}
    arrays = analysis["arrays"]
    sid = engine.source_id(field)
    per_line, bad = {}, []
    for prefix in [p for p, source in _line_prefixes(analysis).items() if source == sid]:
        psf = arrays.get(prefix + "psf")
        wave = _wavelength_of(analysis, prefix)
        ok, reason = status.get((sid, wave), (False, "NOT_COMPUTED"))
        if not ok or not psf or psf.get("map_per_um2") is None:
            bad.append({"wavelength_nm": wave, "reason": reason or "NO_PSF_MAP"})
            continue
        per_line[wave] = (prefix, psf)
    if bad or set(per_line) != set(weights):
        return {"reason": (bad[0]["reason"] if bad else "LINE_MISSING"), "lines": bad}, setting
    ref_prefix = per_line[primary][0]
    ref_point = np.array(arrays[ref_prefix + "rays"]["reference_point_mm"], dtype=float)
    t_axis = np.array(arrays[ref_prefix + "rays"]["tangential_axis"], dtype=float)
    s_axis = np.cross(np.array(arrays[ref_prefix + "rays"]["image_axis"], dtype=float), t_axis)
    otf_t = np.zeros(len(frequencies), dtype=complex)
    otf_s = np.zeros(len(frequencies), dtype=complex)
    total = 0.0
    line_records = []
    sampling = arrays.get(sid + "#poly.sampling")
    if analysis.get("common_frame_requested") and not sampling:
        return {"reason": "NO_LINE_OTF", "lines": []}, setting
    transfers = {line["line_id"]: line for line in sampling[-1]["lines"]} if sampling else {}
    for wave, (prefix, psf) in sorted(per_line.items()):
        w = weights[wave] * result.line_share.get(wave, 0.0)
        if sampling:
            # The Engine has already referred each complex curve to the same origin.
            line = transfers.get(prefix.rstrip("."), {})
            for otf, direction in ((otf_t, "tangential"), (otf_s, "sagittal")):
                curve = line.get("otf_" + direction)
                if not curve or len(curve) != len(freqs) or None in curve:
                    return {"reason": line.get("reason") or "NO_LINE_OTF", "lines": []}, setting
                otf += w * np.array([complex(*pair) for pair in curve])
        else:
            image = np.array(psf["map_per_um2"], dtype=float) * 1e6        # per mm^2
            samples = image.shape[0]
            pitch = 2.0 * psf["half_width_um"] * 1e-3 / samples
            a = (np.arange(samples) - samples // 2) * pitch
            point = np.array(arrays[prefix + "rays"]["reference_point_mm"], dtype=float) - ref_point
            for otf, profile, shift in ((otf_t, image.sum(axis=0), float(point @ t_axis)),
                                        (otf_s, image.sum(axis=1), float(point @ s_axis))):
                otf += w * (np.exp(-2j * math.pi * np.outer(freqs, a + shift)) @ profile) * pitch * pitch
        total += w
        line_records.append({"wavelength_nm": wave, "weight": w, "engine_mtf_tangential": arrays[prefix + "mtf_tangential"],
                             "engine_mtf_sagittal": arrays[prefix + "mtf_sagittal"],
                             "window_light_share": psf.get("window_light_share")})
        if sampling:
            for direction in ("tangential", "sagittal"):
                # Preserve each standalone MTF too: its own plane may differ from the common one.
                line_records[-1]["common_mtf_" + direction] = [
                    math.hypot(*pair) for pair in line["otf_" + direction]
                ]
    for line in line_records:
        line["weight"] /= total
    return {"T": [float(v) for v in np.abs(otf_t) / total],
            "S": [float(v) for v in np.abs(otf_s) / total], "lines": line_records}, setting


def _wavelength_of(analysis: dict, prefix: str) -> float | None:
    for q in analysis["quantities"]:
        if q["quantity_id"].startswith(prefix):
            return float(q["scope"]["wavelength_nm"])
    return None
