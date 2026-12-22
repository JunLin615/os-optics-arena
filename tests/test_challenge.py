import copy
import json

import pytest

from os_eval.challenge import challenge_json_schema, load_challenge
from conftest import CHALLENGE


def document():
    return json.loads(CHALLENGE.read_text())


def test_development_challenge_loads_with_a_stable_digest(challenge):
    again = load_challenge(document())
    assert again.sha256 == challenge.sha256
    assert challenge.challenge.conditions.fields[0].angle_deg == 0
    assert {c.component_id for c in challenge.challenge.components} == {"image_quality", "size", "cost", "yield", "dfx"}


def test_key_order_does_not_change_the_digest(challenge):
    reordered = dict(reversed(list(document().items())))
    assert load_challenge(reordered).sha256 == challenge.sha256


@pytest.mark.parametrize("edit, fragment", [
    (lambda d: d.update(unknown=1), "Extra inputs"),
    (lambda d: d["constraints"].append({"constraint_id": "x", "metric": "no_such_metric", "max": 1}), "unknown metric"),
    (lambda d: d["constraints"].append({"constraint_id": "y", "metric": "efl_mm"}), "min, max or both"),
    (lambda d: d["sampling"].update(pupil_grid=16), "odd"),
    (lambda d: d["conditions"]["fields"].reverse(), "axis"),
    (lambda d: d["conditions"].update(primary_wavelength_nm=550.0), "primary"),
    (lambda d: d["components"][0].update(best=0.1), "distinct"),
    (lambda d: d["tolerance"].update(criterion_frequency_cyc_per_mm=33.0), "criterion frequency"),
    (lambda d: d.update(schema="os-eval.challenge.v0"), "schema"),
])
def test_malformed_challenges_are_refused(edit, fragment):
    doc = document()
    edit(doc)
    with pytest.raises(ValueError, match=fragment):
        load_challenge(doc)


def test_json_schema_is_exported():
    schema = challenge_json_schema()
    assert schema["title"] == "Challenge"
    assert "conditions" in schema["properties"]
