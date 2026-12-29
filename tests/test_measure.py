import math

import numpy as np
import pytest

from os_eval import engine
from os_eval.errors import UNAVAILABLE, VALID
from os_eval.intake import check_submission
from os_eval.measure import measure_nominal, trace_fields
from os_eval.optics import image_metrics
import reference_trace


@pytest.fixture(scope="session")
def submissions(challenge, table):
    import json
    from conftest import FIXTURES
    out = {}
    for name in ("achromat", "singlet", "rear-stop", "nested-stop"):
        document = json.loads((FIXTURES / name / "project.json").read_text())
        out[name] = check_submission(document, "0" * 64, challenge.challenge, table)
    return out


@pytest.fixture(scope="session")
def nominal(submissions, challenge, table):
    return {name: measure_nominal(submissions[name], challenge.challenge, table) for name in ("achromat", "singlet")}


def _model(document, kind):
    return next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == kind)


def _measure_without_mtf(submission, ch, jacobian=True):
    first = engine.first_order(submission, ch)
    fields = trace_fields(submission, ch, first, ch.sampling.pupil_grid, jacobian=jacobian)
    measures, records = image_metrics(fields, ch.conditions, ch.sampling)
    return first, measures, records


@pytest.fixture(scope="session")
def rear_stop(submissions, challenge):
    return _measure_without_mtf(submissions["rear-stop"], challenge.challenge)


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_first_order_matches_an_independent_paraxial_trace(name, submissions, nominal, table, challenge):
    measures, detail = nominal[name]
    primary = challenge.challenge.conditions.primary_wavelength_nm
    expected = reference_trace.paraxial_efl(submissions[name].geometry, table, primary)
    assert measures["efl_mm"].value == pytest.approx(expected, rel=1e-10)
    # Front stop at z = 0 with a 5 mm opening: the entrance pupil is the stop itself.
    assert measures["entrance_pupil_diameter_mm"].value == pytest.approx(10.0, rel=1e-12)
    assert measures["f_number"].value == pytest.approx(expected / 10.0, rel=1e-10)


@pytest.mark.parametrize("name", ["achromat", "singlet", "rear-stop", "nested-stop"])
def test_engine_rays_match_an_independent_tracer(name, submissions, challenge, table):
    ch = challenge.challenge
    sub = submissions[name]
    first = engine.first_order(sub, ch)
    doc = engine.trace_document(sub, ch, (first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm))
    pupil = np.array([[0.0, 0.0], [0.0, 0.875], [0.0, -0.875], [0.625, 0.25], [-0.375, -0.625]])
    for field in ch.conditions.fields:
        traced = engine.trace_field(doc, field, pupil, 0.125)
        for wave in traced.position:
            ours = reference_trace.trace(sub.geometry, table, wave, field.angle_deg, pupil, first.entrance_pupil_z_mm,
                                         first.entrance_pupil_diameter_mm / 2)
            assert traced.arrived[wave].all()
            assert np.max(np.abs(traced.position[wave] - ours)) < 1e-9


def test_achromat_images_better_than_the_singlet(nominal):
    a, s = nominal["achromat"][0], nominal["singlet"][0]
    assert a["mtf_weighted"].value > s["mtf_weighted"].value + 0.2
    assert a["rms_spot_max_um"].value < s["rms_spot_max_um"].value / 2
    assert a["lateral_color_max_um"].value < s["lateral_color_max_um"].value


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_field_records_are_physically_consistent(name, nominal):
    measures, detail = nominal[name]
    axis, *off = detail["fields"]
    assert axis["relative_illumination"] == pytest.approx(1.0)
    assert axis["distortion_pct"] is None and axis["lateral_color_um"] < 1e-9
    assert axis["mtf_tangential"] == pytest.approx(axis["mtf_sagittal"], abs=2e-3)
    for record in off:
        assert record["stray_rays"] == 0
        assert abs(record["distortion_pct"]) < 0.1
        assert record["chief_ray_angle_deg"] == pytest.approx(record["angle_deg"], abs=0.5)
    for metric in measures.values():
        assert metric.state == VALID or metric.metric_id == "min_air_gap_mm"
    assert 0 < measures["mtf_min"].value <= measures["mtf_weighted"].value <= 1


@pytest.mark.parametrize("name", ["achromat", "singlet", "rear-stop", "nested-stop"])
def test_relative_illumination_matches_an_independent_tracer(name, submissions, nominal, rear_stop, challenge, table):
    """The polar etendue quadrature over the Engine's rays equals the same integral over the reference tracer's rays.

    The rear-stop lens has a pupil that the stop, 16.5 mm behind the lens, vignets with the field, so square-grid sums
    would disagree with each other by about 2.5e-4 here."""
    ch = challenge.challenge
    sub = submissions[name]
    if name == "rear-stop":
        first, _, records = rear_stop
    elif name == "nested-stop":
        # A stop inside the cup of the meniscus's concave front: glass surrounds the stop plate.
        first, measures, records = _measure_without_mtf(sub, ch)
        assert records[0]["pupil_edge"]["limited_by"] == ["STOP"]
        assert all(r["stray_rays"] == 0 for r in records)
    else:
        records = nominal[name][1]["fields"]
        first = engine.first_order(sub, ch)
    expected = reference_trace.relative_illumination_polar(
        sub.geometry, table, ch.conditions.primary_wavelength_nm, [f.angle_deg for f in ch.conditions.fields],
        first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm / 2, n_phi=2880)
    # Smooth pupil edges: limited by the 22-step edge bisection (about 1e-6).
    assert [r["relative_illumination"] for r in records] == pytest.approx(expected, abs=2e-6)


def test_a_rear_stop_lens_is_measured_through_its_virtual_entrance_pupil(submissions, rear_stop, challenge, table):
    first, measures, records = rear_stop
    # The stop 20 mm behind the lens front images to a virtual entrance pupil behind the lens.
    assert first.entrance_pupil_z_mm > 20
    # Independent check of the Engine's pupil: through the reference tracer, small-angle rays aimed at the pupil centre
    # meet the stop plane at its centre, and axial rays aimed at the pupil edge meet the stop's rim (paraxially).
    sub = submissions["rear-stop"]
    primary = challenge.challenge.conditions.primary_wavelength_nm
    radius = first.entrance_pupil_diameter_mm / 2
    small = 1e-3
    chief = reference_trace.trace_directions(sub.geometry, table, primary, (0.0, small, math.sqrt(1 - small * small)),
                                             [[0.0, 0.0]], first.entrance_pupil_z_mm, radius, at_stop=True)
    assert abs(chief[0, 1]) < 1e-6
    marginal = reference_trace.trace_directions(sub.geometry, table, primary, (0.0, 0.0, 1.0), [[0.0, 1e-3]],
                                                first.entrance_pupil_z_mm, radius, at_stop=True)
    assert marginal[0, 1] / 1e-3 == pytest.approx(sub.geometry.stop.opening_radius_mm, rel=1e-5)
    assert all(r["stray_rays"] == 0 and not r["unavailable"] for r in records)
    assert all(m.state == VALID for k, m in measures.items() if k not in ("mtf_weighted", "mtf_min"))
    assert records[-1]["relative_illumination"] < 0.99


def test_the_order_of_compound_members_does_not_change_the_measurement(submissions, challenge, table):
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions["achromat"].document)
    _model(document, "COMPOUND")["members"].reverse()
    reversed_ = check_submission(document, "0" * 64, ch, table)
    a = _measure_without_mtf(submissions["achromat"], ch, jacobian=False)
    b = _measure_without_mtf(reversed_, ch, jacobian=False)
    assert a[0] == b[0]
    for metric in ("rms_spot_max_um", "chief_ray_angle_max_deg", "lateral_color_max_um", "total_track_mm"):
        if metric in a[1]:
            assert a[1][metric].state == VALID
    assert {k: v.value for k, v in a[1].items()} == {k: v.value for k, v in b[1].items()}


@pytest.mark.parametrize("name, edge", [("achromat", "5.3"), ("rear-stop", "4")])
def test_light_around_the_stop_plate_is_stray_light_not_image_light(name, edge, submissions, challenge, table):
    """A stop plate smaller than the beam lets light pass around it; a barrel would absorb it, and OS Eval leaves it
    out of every image metric instead of counting it."""
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions[name].document)
    _model(document, "APERTURE_STOP")["edge_radius_mm"] = edge
    leaky = check_submission(document, "0" * 64, ch, table)
    _, nominal_measures, nominal_records = _measure_without_mtf(submissions[name], ch, jacobian=False)
    _, measures, records = _measure_without_mtf(leaky, ch, jacobian=False)
    assert all(r["stray_rays"] > 0 for r in records)
    assert all(r["stray_rays"] == 0 for r in nominal_records)
    # The stop check on the axial pupil edge is not fooled by the light around the plate.
    axial = _measure_without_mtf(leaky, _axial_challenge(ch))[2][0]
    assert axial["pupil_edge"]["limited_by"] == ["STOP"]
    for metric in ("rms_spot_max_um", "lateral_color_max_um", "chief_ray_angle_max_deg"):
        assert measures[metric].state == VALID
        assert measures[metric].value == nominal_measures[metric].value
    assert [r["ray_fraction"] for r in records] == [r["ray_fraction"] for r in nominal_records]


def test_the_engine_imaging_ignores_light_around_the_stop_plate(submissions, challenge, table):
    """The Engine's imaging follows the image-forming route only: with light passing around a shrunken stop plate its
    polychromatic MTF is the nominal one, so OS Eval needs no guard against stray light there."""
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions["achromat"].document)
    _model(document, "APERTURE_STOP")["edge_radius_mm"] = "5.3"
    leaky = check_submission(document, "0" * 64, ch, table)
    results = []
    for sub in (submissions["achromat"], leaky):
        first = engine.first_order(sub, ch)
        fields, _ = trace_fields(sub, ch, first, ch.sampling.pupil_grid, jacobian=False, mtf=True)
        results.append(fields)
    assert all(f.bypass_rays > 0 for f in results[1])
    for nominal_field, leaky_field in zip(*results):
        assert leaky_field.mtf_t == pytest.approx(nominal_field.mtf_t, abs=1e-9)
        assert leaky_field.mtf_s == pytest.approx(nominal_field.mtf_s, abs=1e-9)


def _axial_challenge(ch):
    return ch.model_copy(update={"conditions": ch.conditions.model_copy(update={"fields": ch.conditions.fields[:1]})})


def _with_lens_apertures(document, clear, edge=None):
    sequence = _model(document, "SURFACE_SEQUENCE")
    if edge is not None:
        sequence["edge_radius_mm"] = edge
    for surface in sequence["surfaces"]:
        surface["clear_radius_mm"] = clear
    return document


@pytest.mark.parametrize("name, clear, edge, cause", [
    ("achromat", "4.0", None, "LENS/L1-S1 clips"),             # a rim behind a front stop
    ("rear-stop", "5.0", None, "LENS/L1-S1 clips"),            # a rim in front of a rear stop
    ("rear-stop", "5.0", "5.0", "outside a lens outline"),     # light passes outside the lens, then meets the stop
    ("achromat", "4.5", "4.5", "leaves the lens's route"),     # light passes outside the lens behind the stop
])
def test_a_declared_stop_that_does_not_limit_the_axial_beam_is_refused(name, clear, edge, cause, submissions,
                                                                      challenge, table):
    """Smaller lens apertures than the stop's beam: the lens works at a slower f-number than the declared stop gives."""
    import copy
    from os_eval.errors import EvalError, INVALID_SUBMISSION
    ch = _axial_challenge(challenge.challenge)
    document = _with_lens_apertures(copy.deepcopy(submissions[name].document), clear, edge)
    sub = check_submission(document, "0" * 64, ch, table)
    with pytest.raises(EvalError) as error:
        _measure_without_mtf(sub, ch)
    assert (error.value.status, error.value.code) == (INVALID_SUBMISSION, "STOP_NOT_LIMITING")
    assert cause in str(error.value)


def test_light_outside_a_tight_element_outline_is_blocked_light(submissions, challenge, table):
    """The Engine models no element edge wall: a ray that passes outside the outline at S1 and meets S2 from outside
    ends with MEDIUM_MISMATCH. A barrel would absorb it, so it counts as blocked light and the lens is measured."""
    import copy
    ch = challenge.challenge
    document = _with_lens_apertures(copy.deepcopy(submissions["rear-stop"].document), "6.0", "6.1")
    sub = check_submission(document, "0" * 64, ch, table)
    first, measures, records = _measure_without_mtf(sub, ch)
    assert records[0]["pupil_edge"]["limited_by"] == ["STOP"]
    for metric in ("rms_spot_max_um", "relative_illumination_min", "distortion_max_abs_pct"):
        assert measures[metric].state == VALID


def test_light_around_a_stop_plate_the_size_of_the_lens_is_stray_light(submissions, challenge, table):
    """Plate edge equal to the lens outline: light passing around the plate meets the lens from outside its outline
    (Engine MEDIUM_MISMATCH) and is stray light; the image light is measured as for the same lens with a wide plate."""
    import copy
    ch = challenge.challenge
    wide = _with_lens_apertures(copy.deepcopy(submissions["achromat"].document), "5.6", "5.6")
    tight = copy.deepcopy(wide)
    _model(tight, "APERTURE_STOP")["edge_radius_mm"] = "5.6"
    reference = _measure_without_mtf(check_submission(wide, "0" * 64, ch, table), ch, jacobian=False)
    first, measures, records = _measure_without_mtf(check_submission(tight, "0" * 64, ch, table), ch, jacobian=False)
    assert any(r["stray_rays"] > 0 for r in records)
    for metric in ("rms_spot_max_um", "chief_ray_angle_max_deg", "lateral_color_max_um"):
        assert measures[metric].state == VALID
        assert measures[metric].value == reference[1][metric].value
    assert _measure_without_mtf(check_submission(tight, "0" * 64, ch, table), _axial_challenge(ch))[2][0][
        "pupil_edge"]["limited_by"] == ["STOP"]


NESTED_PAIR = """#! format=csv-surface-table/1
#! units=mm
#! name=nested-pair
#! wavelength_min_nm=450
#! wavelength_max_nm=700

[surfaces]
surface,radius,thickness,material,semi_diameter,edge_semi_diameter
STO,,0.5,,3.0,3.4
S1,-12,3.0,N-BK7,3.9,{outline}
S2,-8,1.0,,3.9,{outline}
S3,30,3.0,N-BK7,6.0,6.5
S4,-60,18.07,,6.0,6.5

[materials]
name,kind,b1,b2,b3,c1,c2,c3,min_nm,max_nm,absorption_per_mm
N-BK7,SELLMEIER,1.03961212,0.231792344,1.01046945,0.00600069867,0.0200179144,103.560653,300,2500,0
"""


def _imported(tmp_path, name, text):
    import importlib.util
    from conftest import ROOT
    spec = importlib.util.spec_from_file_location("build_fixtures", ROOT / "tools" / "build_fixtures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    folder = tmp_path / name
    folder.mkdir()
    (folder / "prescription.csv").write_text(text)
    return module.build(folder / "prescription.csv")


def test_a_nested_stop_before_a_tight_outlined_lens_is_measured(tmp_path, challenge, table):
    """Light beyond a nested stop's plate meets L1 first (out-of-order lineage), leaves through its 3.95 mm outline
    and meets L2 from outside (Engine MEDIUM_MISMATCH): stray light, as with a wide outline."""
    ch = challenge.challenge
    results = {}
    for outline in ("3.95", "4.5"):
        document = _imported(tmp_path, f"pair-{outline}", NESTED_PAIR.format(outline=outline))
        results[outline] = _measure_without_mtf(check_submission(document, "0" * 64, ch, table), ch)
    first, measures, records = results["3.95"]
    assert records[0]["pupil_edge"]["limited_by"] == ["STOP"]
    assert all(r["stray_rays"] > 0 for r in records)
    for metric in ("rms_spot_max_um", "relative_illumination_min", "distortion_max_abs_pct", "chief_ray_angle_max_deg"):
        assert measures[metric].state == VALID
        assert measures[metric].value == pytest.approx(results["4.5"][1][metric].value, rel=1e-9)


def test_a_rim_just_outside_the_stops_beam_does_not_limit_it(submissions, challenge, table):
    """The rear-stop lens's axial beam meets S1 at 5.5643 mm; rims of 5.5645 mm leave the stop limiting."""
    import copy
    ch = _axial_challenge(challenge.challenge)
    nominal = _measure_without_mtf(submissions["rear-stop"], ch)[2][0]
    document = _with_lens_apertures(copy.deepcopy(submissions["rear-stop"].document), "5.5645")
    first, measures, records = _measure_without_mtf(check_submission(document, "0" * 64, ch, table), ch)
    assert records[0]["pupil_edge"]["limited_by"] == ["STOP"]
    assert records[0]["pupil_edge"]["edge_radius_min"] == nominal["pupil_edge"]["edge_radius_min"]


def test_the_stop_is_checked_when_the_image_grid_is_too_small(submissions, challenge):
    ch = challenge.challenge
    tight = ch.model_copy(update={"sampling": ch.sampling.model_copy(update={"pupil_overfill": 1.0})})
    first = engine.first_order(submissions["achromat"], tight)
    fields = trace_fields(submissions["achromat"], tight, first, tight.sampling.pupil_grid)
    assert fields[0].reasons["image"] == "PUPIL_BEYOND_GRID"
    assert fields[0].aperture_limits == ["STOP"]


def test_a_pupil_that_reaches_the_edge_of_the_ray_grid_is_unavailable(submissions, challenge):
    """With no overfill the grid's outer ring passes light, so the grid may have cut the pupil: no image metric."""
    ch = challenge.challenge
    tight = ch.model_copy(update={"sampling": ch.sampling.model_copy(update={"pupil_overfill": 1.0})})
    _, measures, records = _measure_without_mtf(submissions["achromat"], tight, jacobian=False)
    assert measures["rms_spot_max_um"].state == UNAVAILABLE
    assert measures["rms_spot_max_um"].reason == "PUPIL_BEYOND_GRID"


def test_relative_illumination_of_a_pupil_cut_by_two_apertures(submissions, challenge, table):
    """Lens clear apertures far from the rear stop cut the off-axis pupils, which then have corners where the two
    aperture images meet. The 72-azimuth quadrature converges as h^2 there; the reference uses 2880 azimuths."""
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions["rear-stop"].document)
    for surface in _model(document, "SURFACE_SEQUENCE")["surfaces"]:
        surface["clear_radius_mm"] = "5.8"
    vignetted = check_submission(document, "0" * 64, ch, table)
    first, measures, records = _measure_without_mtf(vignetted, ch)
    expected = reference_trace.relative_illumination_polar(
        vignetted.geometry, table, ch.conditions.primary_wavelength_nm, [f.angle_deg for f in ch.conditions.fields],
        first.entrance_pupil_z_mm, first.entrance_pupil_diameter_mm / 2, n_phi=2880)
    assert expected[-1] < 0.86
    assert [r["relative_illumination"] for r in records] == pytest.approx(expected, abs=1e-4)
    assert measures["relative_illumination_min"].value == pytest.approx(expected[-1], abs=1e-4)


def test_a_lens_that_passes_almost_no_light_has_unavailable_image_metrics(submissions, challenge, table):
    import copy
    ch = challenge.challenge
    document = copy.deepcopy(submissions["singlet"].document)
    stop = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "APERTURE_STOP")
    seq = next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE")
    seq["surfaces"][0]["clear_radius_mm"] = "0.5"
    sub = check_submission(document, "0" * 64, ch, table)
    first = engine.first_order(sub, ch)
    # Ray metrics alone (no stop check): too few rays define no image metric.
    measures, _ = image_metrics(trace_fields(sub, ch, first, 17, jacobian=False), ch.conditions, ch.sampling)
    assert stop["opening_radius_mm"] == "5"
    for metric in ("mtf_weighted", "rms_spot_max_um"):
        assert measures[metric].state == UNAVAILABLE
        assert measures[metric].reason == "INSUFFICIENT_RAYS"
    # A full measurement refuses the design: the 0.5 mm rim, not the declared 5 mm stop, limits the beam.
    from os_eval.errors import EvalError, INVALID_SUBMISSION
    with pytest.raises(EvalError) as error:
        trace_fields(sub, ch, first, 17)
    assert (error.value.status, error.value.code) == (INVALID_SUBMISSION, "STOP_NOT_LIMITING")


def test_measurement_is_deterministic(submissions, nominal, challenge, table):
    again, _ = measure_nominal(submissions["achromat"], challenge.challenge, table)
    first, _ = nominal["achromat"]
    assert {k: v.value for k, v in again.items()} == {k: v.value for k, v in first.items()}


@pytest.mark.parametrize("name", ["achromat", "singlet"])
def test_each_line_of_the_polychromatic_mtf_is_the_engine_mtf(name, nominal):
    """Every line's PSF window held its light, and the polychromatic MTF is at most the weighted mean of the Engine's
    line MTFs (the modulus of a weighted sum of OTFs is at most the weighted sum of their moduli)."""
    _, detail = nominal[name]
    for record in detail["fields"]:
        lines = record["mtf_lines"]
        assert sum(line["weight"] for line in lines) == pytest.approx(1.0)
        for line in lines:
            assert min(line["window_light_share"]) > 0.98
        for key, engine_key in (("mtf_tangential", "engine_mtf_tangential"), ("mtf_sagittal", "engine_mtf_sagittal")):
            # Each line must be measured on the same plane as the sum. The standalone
            # MTF uses that plane only on the old stack or in the monochromatic case.
            bound = np.sum([line["weight"] * np.asarray(line.get("common_" + key, line[engine_key]))
                            for line in lines], axis=0)
            assert np.all(np.asarray(record[key]) <= bound + 1e-5)
            assert np.all(np.asarray(record[key]) > 0)


def test_polychromatic_combination_of_one_line_equals_the_engine(submissions, challenge, table):
    ch = challenge.challenge
    primary = ch.conditions.primary_wavelength_nm
    mono = ch.model_copy(update={"conditions": ch.conditions.model_copy(
        update={"wavelengths": tuple(w for w in ch.conditions.wavelengths if w.wavelength_nm == primary)})})
    sub = submissions["achromat"]
    first = engine.first_order(sub, mono)
    fields, _ = trace_fields(sub, mono, first, mono.sampling.pupil_grid, jacobian=False, mtf=True)
    for f in fields:
        (line,) = f.mtf_lines
        assert f.mtf_t == pytest.approx(line["engine_mtf_tangential"], abs=2e-6)
        assert f.mtf_s == pytest.approx(line["engine_mtf_sagittal"], abs=2e-6)


def test_common_frame_transfer_preserves_phase_and_uses_arrived_light(monkeypatch, challenge):
    """A quarter-turn of phase cannot be reproduced by averaging magnitudes."""
    from types import SimpleNamespace
    from os_eval import imaging

    ch = challenge.challenge
    field = ch.conditions.fields[0]
    sid = engine.source_id(field)
    waves = [w.wavelength_nm for w in ch.conditions.wavelengths]
    n = len(ch.sampling.mtf_frequencies_cyc_per_mm)
    lines, quantities, arrays = [], [], {}
    for i, (wave, pair) in enumerate(zip(waves, ([1, 0], [0, 1], [-1, 0]), strict=True)):
        prefix = f"{sid}#{i}."
        arrays[prefix + "rays"] = dict(reference_point_mm=[0, 0, i], image_axis=[0, 0, 1], tangential_axis=[1, 0, 0])
        arrays[prefix + "psf"] = dict(map_per_um2=[[1]], half_width_um=1)
        line = {"line_id": prefix[:-1]}
        for direction in ("tangential", "sagittal"):
            name = prefix + "mtf_" + direction
            quantities.append(dict(quantity_id=name, scope=dict(source_id=sid, wavelength_nm=wave),
                                   state="KNOWN", convergence=dict(converged=True)))
            arrays[name] = [1] * n
            line["otf_" + direction] = [pair if direction == "tangential" else [1, 0]] * n
        lines.append(line)
    arrays[sid + "#poly.sampling"] = [{"lines": list(reversed(lines))}]
    monkeypatch.setattr(imaging, "_run", lambda *args: dict(arrays=arrays, quantities=quantities))
    state = dict(document={"components": []}, challenge=ch, radius_mm=1)
    result = SimpleNamespace(image_na=0.1, spot_reach_um=1, lateral_color_um=0,
                             line_share=dict(zip(waves, [1, 0.5, 1], strict=True)))
    entry, _ = imaging._field_mtf(state, (field, result))
    # Challenge weights 1:2:1 become equal. (1 + i - 1) / 3 has magnitude 1/3.
    assert entry["T"] == pytest.approx([1 / 3] * n)
    assert entry["S"] == pytest.approx([1] * n)
    lines[0]["otf_tangential"][0] = None
    assert imaging._field_mtf(state, (field, result))[0]["reason"] == "NO_LINE_OTF"


def test_combination_matches_the_engines_independent_source_power_sum(monkeypatch, submissions, challenge):
    from os_optics.contracts.imaging import ImagingRequestV1
    from os_eval import imaging

    if "polychromatic" not in ImagingRequestV1.model_fields:
        pytest.skip("reference Engine has no common-frame transfer archive")
    ch = challenge.challenge
    field = ch.conditions.fields[0]
    ch = ch.model_copy(update={"conditions": ch.conditions.model_copy(update={"fields": (field,)})})
    sub = submissions["achromat"]
    first = engine.first_order(sub, ch)
    captured = {}
    original = imaging._run

    def record(*args):
        analysis = original(*args)
        captured.update(analysis["arrays"])
        return analysis

    monkeypatch.setattr(imaging, "_run", record)
    fields, _ = trace_fields(sub, ch, first, ch.sampling.pupil_grid, jacobian=False, mtf=True)
    result = fields[0]
    # On axis all wavelengths have the same arrival fraction, so source powers
    # independently weight the same transfer functions as the evaluator.
    assert len(set(result.line_share.values())) == 1
    for axis, actual in (("tangential", result.mtf_t), ("sagittal", result.mtf_s)):
        expected = captured[engine.source_id(field) + "#poly.mtf_" + axis]
        assert actual == pytest.approx(expected, abs=2e-6)
