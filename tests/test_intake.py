import pytest

from os_eval.errors import INVALID_SUBMISSION, OUT_OF_SCOPE, EvalError
from os_eval.intake import check_submission, read_project
from conftest import FIXTURES


def check(document, challenge, table):
    return check_submission(document, "0" * 64, challenge.challenge, table)


def model(document, kind):
    return next(m["model"] for m in document["optical_models"] if m["model"]["model_kind"] == kind)


@pytest.mark.parametrize("name, pieces, ttl, outline", [("achromat", 2, 55.153, 13.2), ("singlet", 1, 53.044, 13.2),
                                                        ("long-efl", 2, 65.768, 13.2), ("rear-stop", 1, 51.044, 18.0),
                                                        ("nested-stop", 1, 43.64, 12.0)])
def test_fixtures_are_accepted(name, pieces, ttl, outline, project, challenge, table):
    submission = check(project(name), challenge, table)
    assert len(submission.geometry.pieces) == pieces
    assert submission.geometry.total_track_mm == pytest.approx(ttl, abs=1e-9)
    assert submission.geometry.max_outline_diameter_mm == pytest.approx(outline)
    assert any(n["code"] == "SOURCES_REPLACED" for n in submission.notes)


def test_project_digest_is_of_the_exact_bytes():
    _, digest = read_project(FIXTURES / "achromat" / "project.json")
    import hashlib
    assert digest == hashlib.sha256((FIXTURES / "achromat" / "project.json").read_bytes()).hexdigest()


def _edit_material(d):
    d["model_materials"][0]["dispersion"]["b"][0] = "1.44533359"


def _rename_material(d):
    for m in d["model_materials"]:
        if m["material_id"] == "F2":
            m["material_id"] = "SF57"
    model(d, "SURFACE_SEQUENCE")["media"] = ["N-BK7", "SF57"]


def _drop_image(d):
    d["observations"] = []


def _overlap(d):
    model(d, "SURFACE_SEQUENCE")["surfaces"][1]["vertex_z_mm"] = "-1"


def _stop_at(z):
    def edit(d):
        member = next(m for m in model(d, "COMPOUND")["members"] if m["member_id"] == "STOP")
        member["pose"]["position_mm"][2] = z
    return edit


INVALID = [
    ("stop-on-vertex", _stop_at(2.0), "STOP_ON_SURFACE_VERTEX"),
    ("stop-below-engine-resolution", _stop_at(2.0 - 1e-8), "STOP_ON_SURFACE_VERTEX"),
    ("stop-plate-no-width", lambda d: model(d, "APERTURE_STOP").update(edge_radius_mm="5"), "STOP_PLATE_HAS_NO_WIDTH"),
    ("stop-in-glass", _stop_at(3.0), "STOP_PLATE_CROSSES_GLASS"),
    ("dispersion", _edit_material, "MATERIAL_DISPERSION_MISMATCH"),
    ("unlisted", _rename_material, "MATERIAL_NOT_LISTED"),
    ("absorption", lambda d: d["model_materials"][0].update(absorption_coefficient_per_mm="0.01"), "MATERIAL_ABSORPTION_MISMATCH"),
    ("band", lambda d: d["model_materials"][0]["valid_band_nm"].update(min_nm="500"), None),
    ("image", _drop_image, "IMAGE_PLANE_MISSING"),
    ("order", _overlap, None),
    ("schema", lambda d: d.update(project_schema_version="1.0"), "PROJECT_SCHEMA"),
]


@pytest.mark.parametrize("member", ["L1", "Z1"])
def test_a_stop_on_a_rear_vertex_is_refused_whatever_the_member_is_called(member, project, challenge, table):
    """A stop plane on a surface vertex leaves the order in which light meets the two undefined; it is refused
    before any label could decide it."""
    document = project("rear-stop")
    for m in model(document, "COMPOUND")["members"]:
        if m["member_id"] == "STOP":
            m["pose"]["position_mm"][2] = 3.5       # the vertex of S2
        elif member != "L1":
            m["member_id"] = member
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert (error.value.status, error.value.code) == (INVALID_SUBMISSION, "STOP_ON_SURFACE_VERTEX")


@pytest.mark.parametrize("label, edit, code", INVALID, ids=[c[0] for c in INVALID])
def test_invalid_submissions(label, edit, code, project, challenge, table):
    document = project("achromat")
    edit(document)
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status == INVALID_SUBMISSION
    if code:
        assert error.value.code == code


def _decentre(d):
    model(d, "COMPOUND")["members"][1]["pose"]["position_mm"][0] = 0.05


def _conic(d):
    model(d, "SURFACE_SEQUENCE")["surfaces"][0]["conic"] = "-0.5"


def _mirror(d):
    lens = d["components"][0]
    lens["optical_role"] = "mirror"


def _tilted_image(d):
    d["observations"][0]["pose"]["quaternion_wxyz"] = [0.9998477, 0.0174524, 0.0, 0.0]


OUT = [
    ("decentre", _decentre, "NOT_COAXIAL"),
    ("conic", _conic, "SURFACE_FORM"),
    ("mirror", _mirror, None),
    ("tilted-image", _tilted_image, "NOT_COAXIAL"),
    ("configurations", lambda d: d.update(configurations=[{"configuration_id": "a"}]), "CONFIGURATIONS"),
]


@pytest.mark.parametrize("label, edit, code", OUT, ids=[c[0] for c in OUT])
def test_out_of_scope_submissions(label, edit, code, project, challenge, table):
    document = project("achromat")
    edit(document)
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    # The Engine may refuse some of these edits outright; it must never be accepted.
    assert error.value.status in (OUT_OF_SCOPE, INVALID_SUBMISSION)
    if code:
        assert error.value.code == code
        assert error.value.status == OUT_OF_SCOPE


def test_not_json(tmp_path):
    path = tmp_path / "p.json"
    path.write_text("{not json")
    with pytest.raises(EvalError) as error:
        read_project(path)
    assert error.value.code == "PROJECT_NOT_JSON"


PHYSICS = [
    ("gradient", {"kind": "RADIAL_QUADRATIC", "gradient_constant_per_mm": "0.02"}),
    ("axial_gradient", {"kind": "AXIAL_LINEAR", "index_change_per_mm": "0.001"}),
    ("thermo_optic", {"dn_dt_per_k": "0.00001"}),
    ("index_reference", "AIR"),
    ("scattering_coefficient_per_mm", "0.1"),
    ("bulk_loss", {"kind": "NONE"}),
]


@pytest.mark.parametrize("key, value", PHYSICS, ids=[p[0] for p in PHYSICS])
def test_extra_material_physics_is_refused(key, value, project, challenge, table):
    document = project("achromat")
    document["model_materials"][1][key] = value
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status == INVALID_SUBMISSION
    assert error.value.code in ("MATERIAL_PHYSICS_NOT_ALLOWED", "PROJECT_REJECTED")


def test_missing_absorption_is_refused(project, challenge, table):
    document = project("achromat")
    del document["model_materials"][0]["absorption_coefficient_per_mm"]
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.code == "MATERIAL_ABSORPTION_MISMATCH"


@pytest.mark.parametrize("environment", [
    {"air_model": "EDLEN_1953_OPTICSTUDIO", "pressure_pa": "101325", "temperature_c": "20"},
    {"air_model": "EDLEN_1953_OPTICSTUDIO", "pressure_pa": "0", "temperature_c": "80"},
    None,
], ids=["air", "hot", "absent"])
def test_environment_must_be_the_challenge_environment(environment, project, challenge, table):
    document = project("achromat")
    if environment is None:
        del document["environment"]
    else:
        document["environment"] = environment
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.code == "ENVIRONMENT_MISMATCH"


MALFORMED = [
    ("component-not-object", lambda d: d["components"].append(7)),
    ("model-id-list", lambda d: d["components"][0].update(optical_model_id=["prescription"])),
    ("observations-not-list", lambda d: d.update(observations={"image": 1})),
    ("material-not-object", lambda d: d["model_materials"].append("N-BK7")),
    ("member-not-object", lambda d: model(d, "COMPOUND")["members"].append(None)),
]


@pytest.mark.parametrize("label, edit", MALFORMED, ids=[m[0] for m in MALFORMED])
def test_malformed_projects_are_invalid_not_crashes(label, edit, project, challenge, table):
    document = project("achromat")
    edit(document)
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status == INVALID_SUBMISSION


def test_image_plane_properties_are_not_used(project, challenge, table):
    document = project("achromat")
    document["observations"][0]["aperture"] = {"shape": "circle", "radius_mm": 0.001}
    submission = check(document, challenge, table)
    assert any(n["code"] == "IMAGE_PLANE_NORMALIZED" for n in submission.notes)


def test_element_band_must_cover_the_challenge(project, challenge, table):
    document = project("achromat")
    model(document, "SURFACE_SEQUENCE")["valid_band_nm"]["min_nm"] = "600"
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.code == "ELEMENT_BAND_TOO_NARROW"


def test_stepped_cemented_piece_reaches_the_larger_bounding_edge(project, challenge, table):
    document = project("achromat")
    surfaces = model(document, "SURFACE_SEQUENCE")["surfaces"]
    surfaces[1]["edge_radius_mm"] = "5.8"
    surfaces[2]["edge_radius_mm"] = "5.8"
    submission = check(document, challenge, table)
    crown, flint = submission.geometry.pieces
    assert crown.outline_radius_mm == pytest.approx(6.6)
    assert flint.outline_radius_mm == pytest.approx(5.8)


@pytest.mark.parametrize("data", [
    b"[" * 200000,
    b'{"radius_mm": ' + b"1" * 5001 + b"}",
    b'{"a": 1, "a": 2}',
    b'{"a": NaN}',
    b'\xff\xfe{"a": 1}',
], ids=["deep", "huge-int", "duplicate-key", "nan", "bad-utf8"])
def test_hostile_bytes_are_invalid_not_crashes(data, tmp_path):
    path = tmp_path / "p.json"
    path.write_bytes(data)
    with pytest.raises(EvalError) as error:
        read_project(path)
    assert error.value.code == "PROJECT_NOT_JSON"


def test_missing_path_is_reported(tmp_path):
    with pytest.raises(EvalError) as error:
        read_project(tmp_path / "absent.json")
    assert error.value.code == "PROJECT_MISSING"


def test_specification_fidelity_is_out_of_scope(project, challenge, table):
    document = project("achromat")
    model(document, "SURFACE_SEQUENCE")["fidelity"] = "SPECIFICATION_ENVELOPE"
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status in (OUT_OF_SCOPE, INVALID_SUBMISSION)


def test_member_wrapper_fields_are_out_of_scope(project, challenge, table):
    document = project("achromat")
    member = next(m for m in document["optical_models"] if m["model"]["model_kind"] == "SURFACE_SEQUENCE")
    member["design_geometry"] = {"kind": "ANY"}
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status in (OUT_OF_SCOPE, INVALID_SUBMISSION)


def test_a_table_other_than_the_bound_one_is_refused(project, challenge, table):
    import dataclasses
    other = dataclasses.replace(table, sha256="f" * 64)
    with pytest.raises(ValueError, match="bound"):
        check(project("achromat"), challenge, other)


def test_a_stop_behind_the_image_is_refused(project, challenge, table):
    document = project("achromat")
    model(document, "COMPOUND")["members"][0]["pose"]["position_mm"][2] = 70.0
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.status == INVALID_SUBMISSION


@pytest.mark.parametrize("pressure", ["1e-400", "0.0000000000000000001"])
def test_environment_is_compared_exactly(pressure, project, challenge, table):
    document = project("achromat")
    document["environment"]["pressure_pa"] = pressure
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert error.value.code == "ENVIRONMENT_MISMATCH"


def test_equal_spellings_of_the_environment_are_accepted(project, challenge, table):
    document = project("achromat")
    document["environment"].update(pressure_pa="0.0", temperature_c="2e1")
    check(document, challenge, table)


def test_a_member_pose_without_a_position_sits_at_the_origin(project, challenge, table):
    """The Engine and intake accept a pose with only its rotation; the evaluator's member order must too."""
    from os_eval import engine
    nominal = check(project("achromat"), challenge, table)
    document = project("achromat")
    for m in model(document, "COMPOUND")["members"]:
        if m["member_id"] == "L1":
            m["pose"]["position_mm"][2] = 0.0
            del m["pose"]["position_mm"]
        else:
            m["pose"]["position_mm"][2] = -2.0
    model(document, "COMPOUND")["envelope"]["z_min_mm"] = "-2"
    document["observations"][0]["pose"]["position_mm"][2] -= 2.0
    shifted = check(document, challenge, table)
    ch = challenge.challenge
    a, b = engine.first_order(nominal, ch), engine.first_order(shifted, ch)
    assert b.efl_mm == pytest.approx(a.efl_mm, rel=1e-12)
    assert b.entrance_pupil_z_mm == pytest.approx(a.entrance_pupil_z_mm - 2.0, abs=1e-9)
    assert engine.required_lineage(shifted) == engine.required_lineage(nominal)


@pytest.mark.parametrize("name", ["OSEVAL-F0", "OSEVAL-F0-P", "oseval_lens"])
def test_a_lens_named_like_an_evaluator_component_is_refused(name, project, challenge, table):
    document = project("singlet")
    for c in document["components"]:
        if c.get("optical_role") == "lens":
            c["instance_id"] = name
    with pytest.raises(EvalError) as error:
        check(document, challenge, table)
    assert (error.value.status, error.value.code) == (INVALID_SUBMISSION, "RESERVED_INSTANCE_ID")
