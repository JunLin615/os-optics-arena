"""The evaluate pipeline: submission manifests, claimed scores, the result record and the CLI."""

from importlib import metadata
import json
import shutil

import pytest

from conftest import FIXTURES
from os_eval.errors import CONSTRAINT_FAILED, INVALID_SUBMISSION
from os_eval.evaluate import RESULT_SCHEMA, evaluate, text_report


def _manifest(tmp_path, body, project="long-efl"):
    shutil.copy(FIXTURES / project / "project.json", tmp_path / "project.json")
    path = tmp_path / "submission.json"
    path.write_text(json.dumps(body))
    return path


@pytest.fixture(scope="module")
def plain(challenge):
    return evaluate(FIXTURES / "long-efl" / "project.json", challenge)


def test_a_hard_failure_reports_every_failed_constraint_and_skips_the_tolerance_run(plain):
    assert plain["schema"] == RESULT_SCHEMA and plain["status"] == CONSTRAINT_FAILED and plain["total"] is None
    failed = {c["constraint_id"] for c in plain["constraints"] if c["outcome"] == "FAIL"}
    assert failed == {"focal_length", "aperture", "track_length"}
    assert plain["metrics"]["tolerance_yield"]["state"] == "NOT_EVALUATED"
    assert plain["runtime"]["packages"]["os-optics"] == metadata.version("os-optics")  # pinned or sibling main
    assert "CONSTRAINT_FAILED" in text_report(plain)


def test_a_false_claimed_score_has_no_effect(tmp_path, plain, challenge):
    claimed = {"total": 100.0, "status": "SCORED", "metrics": {"efl_mm": 50.0}}
    result = evaluate(_manifest(tmp_path, {"schema": "os-eval.submission.v1", "project": "project.json",
                                           "claimed": claimed}), challenge)
    assert result["claimed"] == {"received": claimed, "used": False}
    for key in ("status", "code", "total", "components", "constraints", "metrics", "project_sha256"):
        assert result[key] == plain[key]


@pytest.mark.parametrize("body, code", [
    ({"schema": "os-eval.submission.v1", "project": "../elsewhere.json"}, "MANIFEST_PROJECT_PATH"),
    ({"schema": "os-eval.submission.v1", "project": "project.json", "score": 1}, "MANIFEST_FORM"),
    ({"schema": "os-eval.submission.v1", "project": "missing.json"}, "PROJECT_MISSING"),
])
def test_malformed_manifests_are_invalid_submissions(tmp_path, body, code, challenge):
    result = evaluate(_manifest(tmp_path, body), challenge)
    assert (result["status"], result["code"]) == (INVALID_SUBMISSION, code)
    assert result["total"] is None and result["metrics"] == {}
