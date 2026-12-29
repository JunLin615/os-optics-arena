"""Cost index, DFX screening, tolerance Monte Carlo and scoring."""

import copy
import math

import numpy as np
import pytest

from os_eval import engine, tolerance
from os_eval.cost import cost_breakdown
from os_eval.dfx import dfx_metrics
from os_eval.errors import CONSTRAINT_FAILED, EVALUATION_FAILED, SCORED, UNAVAILABLE, VALID
from os_eval.intake import check_submission
from os_eval.measures import unavailable, valid
from os_eval.scoring import score, utility


def _check(project, name, challenge, table):
    return check_submission(project(name), "0" * 64, challenge.challenge, table)


# --- cost ---------------------------------------------------------------------------------------------------------

def test_cost_index_of_the_singlet_follows_the_documented_formula(project, challenge, table):
    ch = challenge.challenge
    model = ch.cost_model
    sub = _check(project, "singlet", challenge, table)
    b = cost_breakdown(sub.geometry, table, model)
    piece = sub.geometry.pieces[0]
    front, back = piece.axial_extent_mm
    d = 2 * piece.outline_radius_mm + model.glass_blank_allowance_mm
    t = back - front + model.glass_blank_allowance_mm
    glass = math.pi / 4 * d * d * t * 2.51 / 1000 * model.glass_cost_per_g * 1.0
    faces = 0.0
    for s in (piece.front, piece.back):
        steep = s.clear_radius_mm / abs(s.radius_mm)
        faces += model.surface_base * (2 * s.clear_radius_mm / model.surface_diameter_ref_mm) ** model.surface_diameter_exponent \
            * (1 + model.surface_steepness_coefficient * steep * steep)
    assert b["parts"]["glass"] == pytest.approx(glass, rel=1e-12)
    assert b["parts"]["surfaces"] == pytest.approx(faces, rel=1e-12)
    assert b["parts"]["cementing"] == 0
    assert b["total"] == pytest.approx(glass + faces + model.element_centering + model.mechanical_group_assembly, rel=1e-12)


def test_a_cemented_doublet_pays_for_four_faces_one_interface_and_one_element(project, challenge, table):
    b = cost_breakdown(_check(project, "achromat", challenge, table).geometry, table, challenge.challenge.cost_model)
    assert len(b["faces"]) == 4 and b["cemented_interfaces"] == 1 and b["elements"] == 1
    assert b["parts"]["cementing"] == challenge.challenge.cost_model.cemented_interface
    # F2 is denser and priced 1.6 times N-BK7: its blank costs more per millimetre of thickness.
    bk7, f2 = b["pieces"]
    assert f2["cost"] / f2["blank_thickness_mm"] > 1.6 * 3.61 / 2.51 * bk7["cost"] / bk7["blank_thickness_mm"] * 0.99


def test_a_plane_face_costs_the_plane_factor_of_a_flat_sphere(project, challenge, table):
    model = challenge.challenge.cost_model
    document = project("singlet")
    seq = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE")
    seq["surfaces"][1]["radius_mm"] = None
    plane = cost_breakdown(check_submission(document, "0" * 64, challenge.challenge, table).geometry, table, model)
    face = plane["faces"][1]
    expected = model.surface_base * model.surface_plane_factor * (11.2 / model.surface_diameter_ref_mm)
    assert face["steepness"] == 0 and face["cost"] == pytest.approx(expected, rel=1e-12)


# --- DFX ----------------------------------------------------------------------------------------------------------

def test_dfx_runs_the_kit_screening(project, challenge):
    ch = challenge.challenge
    clean = dfx_metrics(project("singlet"), ch.dfx)
    assert (clean["dfx_score"].value, clean["dfx_fail_count"].value) == (1.0, 0.0)
    achromat = dfx_metrics(project("achromat"), ch.dfx)
    assert (achromat["dfx_score"].value, achromat["dfx_fail_count"].value) == (1.0, 0.0)
    advisory = dfx_metrics(project("rear-stop"), ch.dfx)          # clear apertures close to the edge
    assert advisory["dfx_score"].detail["counts"] == {"ADVISORY": 4, "NOT_APPLICABLE": 12, "PASS": 4}
    assert advisory["dfx_score"].value == pytest.approx((4 + 0.5 * 4) / 8)


def test_dfx_counting_rules(monkeypatch, challenge):
    ch = challenge.challenge
    def rows(*outcomes):
        return {"rows": [{"family": "DFM", "outcome": o, "rule_id": f"R{i}", "subject": {"id": "L1"}}
                         for i, o in enumerate(outcomes)]}
    import os_eval.dfx as dfx
    monkeypatch.setattr(dfx, "kit_report", lambda document, model: rows("PASS", "FAIL", "MANUAL_REVIEW", "NOT_APPLICABLE"))
    m = dfx_metrics({}, ch.dfx)
    assert m["dfx_score"].value == pytest.approx(1.5 / 3) and m["dfx_fail_count"].value == 1
    report = rows("PASS", "NOT_EVALUATED", "FAIL")
    report["rows"][1].update(rule_id="FAB.AOI.MAX", reason="NO_SAVED_RUN")
    report["rows"][2].update(rule_id="FAB.CA.MOUNT.MIN")
    monkeypatch.setattr(dfx, "kit_report", lambda document, model: report)
    score = dfx_metrics({}, ch.dfx)["dfx_score"]
    assert score.value == 1 and score.detail["counts"] == {"PASS": 1}
    extra = score.detail["supplemental_rules"]
    assert extra[0]["reason"] == "NO_SAVED_RUN" and extra[1]["outcome"] == "FAIL"
    monkeypatch.setattr(dfx, "kit_report", lambda document, model: rows("PASS", "NOT_EVALUATED"))
    m = dfx_metrics({}, ch.dfx)
    assert m["dfx_score"].state == UNAVAILABLE and m["dfx_fail_count"].reason == "DFX_RULE_NOT_EVALUATED"


# --- tolerance ----------------------------------------------------------------------------------------------------

def test_best_focus_minimizes_the_largest_spot_within_the_compensator():
    rng = np.random.default_rng(4)
    terms = [(float(a), float(b), float(c)) for a, b, c in zip(rng.uniform(1e-5, 4e-5, 3), rng.uniform(-2e-5, 2e-5, 3),
                                                                rng.uniform(1e-4, 1e-3, 3))]
    terms = [(a, b, max(c, b * b / a * 1.01)) for a, b, c in terms]        # each a + 2 b z + c z^2 stays positive
    zs = np.linspace(-0.2, 0.2, 400001)
    brute = np.max([np.sqrt(a + 2 * b * zs + c * zs * zs) for a, b, c in terms], axis=0)
    dz, rms = tolerance.best_focus(terms, 0.2)
    assert rms == pytest.approx(1000 * brute.min(), rel=1e-7)
    assert abs(dz - zs[np.argmin(brute)]) < 1e-4
    dz0, rms0 = tolerance.best_focus(terms, 0.0)
    assert dz0 == 0.0 and rms0 == pytest.approx(1000 * brute[200000], rel=1e-12)


def test_focus_terms_reproduce_a_shifted_image_plane(project, challenge, table):
    """``a + 2 b dz + c dz^2`` equals the mean-square spot traced on a plane moved by ``dz``."""
    ch = challenge.challenge
    sub = _check(project, "achromat", challenge, table)
    first = engine.first_order(sub, ch)
    pupil = (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm)
    weights = {w.wavelength_nm: w.weight for w in ch.conditions.wavelengths}
    grid = engine.pupil_grid(11, ch.sampling.pupil_overfill)
    field = ch.conditions.fields[-1]
    doc = engine.trace_document(sub, ch, pupil)
    a, b, c = tolerance._focus_terms(engine.trace_field(doc, field, grid, 0.25, None, engine.required_lineage(sub)), weights)
    dz = 0.15
    doc["observations"][0]["pose"]["position_mm"][2] += dz
    moved = tolerance._focus_terms(engine.trace_field(doc, field, grid, 0.25, None, engine.required_lineage(sub)), weights)
    assert moved[0] == pytest.approx(a + 2 * b * dz + c * dz * dz, rel=1e-6)


def _members(sub, ch):
    first = engine.first_order(sub, ch)
    doc = engine.trace_document(sub, ch, (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm))
    return doc, tolerance._members(doc, tolerance._root(doc, sub.lens_model_id))


def test_perturbations_stack_up_through_the_barrel(challenge, table):
    """Two singlets and a stop: thickness and gap errors move every later member; radii scale; poses tilt."""
    import json
    from conftest import FIXTURES
    ch = challenge.challenge
    document = json.loads((FIXTURES / "achromat" / "project.json").read_text())
    sub = check_submission(document, "0" * 64, ch, table)
    doc, members = _members(sub, ch)
    errors = [{"member_id": "STOP", "gap_mm": 0.0},
              {"member_id": "L1", "gap_mm": 0.03, "radius_factor": [1.01, 1.0, 0.99], "thickness_mm": [0.02, -0.01],
               "decenter_mm": [0.01, -0.02], "tilt_rad": [1e-3, 0.0]}]
    new, centres = tolerance.perturbed_document(doc, sub.lens_model_id, errors)
    l1 = next(m["model"] for m in new["optical_models"] if m["model_id"] == "prescription-L1")
    assert [float(s["vertex_z_mm"]) for s in l1["surfaces"]] == pytest.approx([0.0, 4.02, 6.01])
    assert [float(s["radius_mm"]) for s in l1["surfaces"]] == pytest.approx([32.048 * 1.01, -18.411, -63.337 * 0.99])
    pose = next(m for m in tolerance._root(new, sub.lens_model_id)["members"] if m["member_id"] == "L1")["pose"]
    assert pose["position_mm"] == pytest.approx([0.01, -0.02, 2.03])
    w, x, y, z = pose["quaternion_wxyz"]
    assert (w, x) == pytest.approx((math.cos(5e-4), math.sin(5e-4))) and y == pytest.approx(0) and z == pytest.approx(0)
    assert centres == {"L1": (0.01, -0.02)}
    # The input document is untouched.
    assert doc["optical_models"] != new["optical_models"]


def test_draws_are_seeded_per_build(project, challenge, table):
    ch = challenge.challenge
    _, members = _members(_check(project, "achromat", challenge, table), ch)
    one = tolerance.draw(np.random.default_rng([7, 3]), members, ch.tolerance)
    two = tolerance.draw(np.random.default_rng([7, 3]), members, ch.tolerance)
    other = tolerance.draw(np.random.default_rng([7, 4]), members, ch.tolerance)
    assert one == two and one != other
    l1 = next(e for e in one if e["member_id"] == "L1")
    assert all(abs(f - 1) <= ch.tolerance.radius_fraction for f in l1["radius_factor"])
    assert all(abs(t) <= ch.tolerance.center_thickness_mm for t in l1["thickness_mm"])


def test_the_compensator_recovers_a_defocused_image_plane(project, challenge, table):
    """The nominal build of an achromat with its image plane 0.15 mm out passes only with the compensator."""
    ch = challenge.challenge
    document = project("achromat")
    document["observations"][0]["pose"]["position_mm"][2] += 0.15
    sub = check_submission(document, "0" * 64, ch, table)
    first = engine.first_order(sub, ch)
    nothing = {"samples": 1, "radius_fraction": 0.0, "center_thickness_mm": 0.0, "air_gap_mm": 0.0,
               "element_decenter_mm": 0.0, "element_tilt_arcmin": 0.0}
    for compensator, passes in ((0.2, True), (0.0, False)):
        tight = ch.model_copy(update={"tolerance": ch.tolerance.model_copy(update=dict(nothing, focus_compensator_mm=compensator))})
        m = tolerance.tolerance_metrics(sub, tight, first)["tolerance_yield"]
        assert m.detail["nominal"]["passed"] is passes
        assert m.value == (1.0 if passes else 0.0)
    assert m.detail["nominal"]["rms_um"] > ch.tolerance.criterion_max_um


def test_the_monte_carlo_is_reproducible_and_independent_of_the_process_count(monkeypatch, project, challenge, table):
    ch = challenge.challenge
    small = ch.model_copy(update={"tolerance": ch.tolerance.model_copy(update={"samples": 4})})
    sub = _check(project, "achromat", challenge, table)
    first = engine.first_order(sub, small)
    runs = []
    for count in ("1", "3"):
        monkeypatch.setenv("OSEVAL_WORKERS", count)
        runs.append(tolerance.tolerance_metrics(sub, small, first)["tolerance_yield"])
    assert runs[0].value == runs[1].value and runs[0].detail == runs[1].detail
    builds = runs[0].detail["builds"]
    assert [b["build"] for b in builds] == [0, 1, 2, 3] and len({b["rms_um"] for b in builds}) == 4
    low, high = runs[0].detail["wilson_95"]
    assert low <= runs[0].value <= high


def test_wilson_interval():
    assert tolerance._wilson(32, 32)[0] == pytest.approx(0.8928208, rel=1e-6)
    assert tolerance._wilson(0, 32)[1] == pytest.approx(0.1071792, rel=1e-6)


def test_focus_and_nominal_rms_agree_with_unequal_vignetting(challenge):
    from os_eval.optics import FieldResult

    ch = challenge.challenge
    weights = {w.wavelength_nm: w.weight for w in ch.conditions.wavelengths}
    waves = sorted(weights)
    coords = np.array([[0., 0.], [0., 0.1], [0., -0.1]])
    masks = {wave: np.ones(3, dtype=bool) for wave in waves}
    masks[waves[0]][1:] = False
    positions = {wave: coords * (i + 1) + 0.01 * i for i, wave in enumerate(waves)}
    trace = engine.FieldTrace("axis", 0., coords, 0.1, masks, positions,
                              {w: np.tile([0., 0., 1.], (3, 1)) for w in waves}, [],
                              {w: np.zeros(3, dtype=bool) for w in waves})
    nominal = FieldResult(trace, ch.conditions, ch.sampling)
    assert nominal.rms_spot_um == pytest.approx(1000 * math.sqrt(tolerance._focus_terms(trace, weights)[0]))


def test_outline_follows_the_perturbed_surface_in_world_coordinates(project):
    doc = project("achromat")
    doc["components"][0]["nominal_pose"]["position_mm"][2] = 10.
    errors = [{"member_id": "STOP", "gap_mm": 0.0},
              {"member_id": "L1", "gap_mm": 0.03, "radius_factor": [1., 1., 1.], "thickness_mm": [0.02, -0.01],
               "decenter_mm": [0.01, -0.02], "tilt_rad": [0., math.pi / 6]}]
    new, _ = tolerance.perturbed_document(doc, "prescription", errors)
    route = tolerance._build_route(new, "prescription", ())
    assert route.outlines["LENS/STOP-stop"] == pytest.approx((10., 5.))
    rim = 6.01 - (63.337 - math.sqrt(63.337**2 - 6.6**2))
    nx, nz = 0.5, math.sqrt(0.75)
    assert route.outlines["LENS/L1-S3"] == pytest.approx((12.03 + rim * nz, 6.6, 0.01 + rim * nx, -0.02, nx, 0., nz))
    # The short test segment crosses only the tilted rim plane.
    x, z = 0.01 + rim * nx + 6.7 * nz, 12.03 + rim * nz - 6.7 * nx
    path = {"segments": [{"start_mm": [x, -0.02, z - 0.1], "end_mm": [x, -0.02, z + 0.1]}]}
    assert engine._passed_outside(path, "LENS/L1-S3", route.outlines)


@pytest.mark.parametrize("failure, expected", [("SOURCE_MISSING", "BUILD_TRACE_FAILED"),
                                               ("MEMBER_OUTSIDE_ENVELOPE", "BUILD_INTERFERENCE"),
                                               ("SURFACES_INTERSECT", "BUILD_INTERFERENCE")])
def test_real_engine_refusals_in_one_build(project, challenge, table, failure, expected):
    from os_optics.local import LocalRunError, trace_system_pupil

    ch = _gaps_only(challenge.challenge, 1, 0.)
    sub = _check(project, "achromat", challenge, table)
    doc = engine.trace_document(sub, ch, (0., 10.))
    root = tolerance._root(doc, sub.lens_model_id)
    if failure == "SOURCE_MISSING":
        doc["components"] = doc["components"][:1]
        with pytest.raises(LocalRunError, match=failure):
            trace_system_pupil(doc, source_id=engine.source_id(ch.conditions.fields[0]), pupil_coordinates=[[0., 0.]])
    elif failure == "MEMBER_OUTSIDE_ENVELOPE":
        root["envelope"]["diameter_mm"] = "4"
    else:
        tolerance._root(doc, "prescription-L1")["surfaces"][0]["radius_mm"] = "7.2"
    state = {"document": doc, "root_id": sub.lens_model_id, "seed": 5, "challenge": ch,
             "members": tolerance._members(doc, root), "fields": ch.conditions.fields[:1],
             "route": engine.required_lineage(sub), "coordinates": np.array([[0., 0.]])}
    build = tolerance._run_build(state, 0)
    assert build.get("reason") == expected, build
    assert build["passed"] is (None if failure == "SOURCE_MISSING" else False)
    assert failure in build["message"]


def _state_times_item(state, item):
    return state["factor"] * item


def test_parallel_worker_state_on_spawn(monkeypatch):
    from os_eval import parallel
    monkeypatch.setattr(parallel.multiprocessing, "get_all_start_methods", lambda: ["spawn"])
    monkeypatch.setenv("OSEVAL_WORKERS", "2")
    assert parallel.run(_state_times_item, [2, 1], {"factor": 3}) == [6, 3]


# --- scoring ------------------------------------------------------------------------------------------------------

def _measures(**values):
    return {k: (valid(k, v) if not isinstance(v, str) else unavailable(k, v)) for k, v in values.items()}


GOOD = dict(efl_mm=50.0, f_number=5.0, total_track_mm=56.0, max_outline_diameter_mm=13.2, min_center_thickness_mm=2.0,
            min_edge_thickness_mm=2.0, distortion_max_abs_pct=0.1, relative_illumination_min=0.99, dfx_fail_count=0,
            mtf_weighted=0.45, cost_index=40.0, tolerance_yield=0.75, dfx_score=1.0)


def test_utility_is_linear_and_clamped_in_either_direction():
    assert utility(0.45, 0.1, 0.8) == pytest.approx(0.5)
    assert utility(40.0, 60.0, 20.0) == pytest.approx(0.5)
    assert utility(0.0, 0.1, 0.8) == 0.0 and utility(100.0, 60.0, 20.0) == 0.0 and utility(10.0, 60.0, 20.0) == 1.0


def test_the_total_is_the_weighted_utility_mean(challenge):
    ch = challenge.challenge
    result = score(_measures(**GOOD), ch)
    assert result["status"] == SCORED
    u = {"image_quality": 0.5, "size": 0.5, "cost": 0.5, "yield": 0.5, "dfx": 1.0}
    expected = 100 * sum(c.weight * u[c.component_id] for c in ch.components) / sum(c.weight for c in ch.components)
    assert result["total_unrounded"] == pytest.approx(expected, rel=1e-12)
    assert result["total"] == round(expected, 3)


def test_constraint_bounds_are_inclusive_and_must_be_demonstrated(challenge):
    ch = challenge.challenge
    assert score(_measures(**dict(GOOD, efl_mm=51.0, f_number=5.05)), ch)["status"] == SCORED
    failed = score(_measures(**dict(GOOD, efl_mm=51.0001)), ch)
    assert failed["status"] == CONSTRAINT_FAILED and failed["total"] is None
    assert next(r for r in failed["constraints"] if r["metric"] == "efl_mm")["outcome"] == "FAIL"
    unknown = score(_measures(**dict(GOOD, relative_illumination_min="PUPIL_BEYOND_SEARCH")), ch)
    assert unknown["status"] == CONSTRAINT_FAILED
    record = next(r for r in unknown["constraints"] if r["metric"] == "relative_illumination_min")
    assert (record["outcome"], record["reason"]) == ("NOT_DEMONSTRATED", "PUPIL_BEYOND_SEARCH")


def test_an_unavailable_scored_metric_is_not_scored(challenge):
    result = score(_measures(**dict(GOOD, mtf_weighted="PUPIL_UNDERSAMPLED")), challenge.challenge)
    assert (result["status"], result["code"], result["total"]) == (EVALUATION_FAILED, "SCORED_METRIC_UNAVAILABLE", None)


def _gaps_only(ch, samples, gap):
    nothing = {"samples": samples, "radius_fraction": 0.0, "center_thickness_mm": 0.0, "air_gap_mm": gap,
               "element_decenter_mm": 0.0, "element_tilt_arcmin": 0.0}
    return ch.model_copy(update={"tolerance": ch.tolerance.model_copy(update=nothing)})


def test_a_build_whose_bodies_collide_is_a_failed_build(project, challenge, table):
    """Air-gap errors that drive a lens into the stop plate give builds a barrel could not assemble: they fail the
    yield (BUILD_INTERFERENCE) instead of making it unavailable."""
    sub = _check(project, "nested-stop", challenge, table)
    loose = _gaps_only(challenge.challenge, 6, 0.2)
    m = tolerance.tolerance_metrics(sub, loose, engine.first_order(sub, loose))["tolerance_yield"]
    assert m.state == VALID
    hit = [b for b in m.detail["builds"] if b.get("reason") == "BUILD_INTERFERENCE"]
    assert hit and m.detail["interfering"] == len(hit)
    assert all(b["passed"] is False and "OPTICAL_BODIES" in b["message"] for b in hit)
    assert m.value <= 1 - len(hit) / 6


def test_a_genuine_trace_failure_still_leaves_the_yield_unavailable(monkeypatch, project, challenge, table):
    from os_eval.errors import failed
    sub = _check(project, "achromat", challenge, table)
    small = _gaps_only(challenge.challenge, 2, 0.0)
    first = engine.first_order(sub, small)

    def broken(*args, **kwargs):
        raise failed("ENGINE_TRACE", "a numerical failure")
    monkeypatch.setenv("OSEVAL_WORKERS", "1")
    monkeypatch.setattr(tolerance, "evaluate_build", broken)
    m = tolerance.tolerance_metrics(sub, small, first)["tolerance_yield"]
    assert m.state == UNAVAILABLE and m.reason == "BUILD_TRACE_FAILED"
