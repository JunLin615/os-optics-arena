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


def test_unexpected_failure_produces_an_unscored_record(monkeypatch, challenge):
    def broken(_path):
        raise RuntimeError("implementation detail")
    monkeypatch.setattr("os_eval.evaluate.read_submission", broken)
    result = evaluate("example", challenge)
    assert (result["status"], result["code"], result["total"]) == ("EVALUATION_FAILED", "EVALUATOR_ERROR", None)
    assert "RuntimeError" in text_report(result)
    assert "implementation detail" not in json.dumps(result)


class _FakeDistribution:
    def __init__(self, direct_url):
        self._text = direct_url

    def read_text(self, name):
        assert name == "direct_url.json"
        return self._text


@pytest.mark.parametrize("direct_url, expected", [
    (None, None),  # an index or hashed-lock install
    (json.dumps({"url": "https://x-access-token:SECRET@github.com/JunLin615/os-optics",
                 "vcs_info": {"vcs": "git", "commit_id": "a" * 40, "requested_revision": "a" * 40}}),
     {"kind": "vcs", "vcs": "git", "url": "https://github.com/JunLin615/os-optics", "commit": "a" * 40}),
    (json.dumps({"url": "file:///home/someone/os-optics", "vcs_info": {"vcs": "git", "commit_id": "a" * 40}}),
     {"kind": "vcs", "vcs": "git", "url": None, "commit": "a" * 40}),  # a local checkout: never its path
    (json.dumps({"url": "https://example.org/os_optics-0.18.0-py3-none-any.whl",
                 "archive_info": {"hashes": {"sha256": "b" * 64}}}), {"kind": "archive", "sha256": "b" * 64}),
    (json.dumps({"url": "file:///home/someone/os-optics", "dir_info": {"editable": True}}),
     {"kind": "local_directory", "editable": True}),
    ("not json", {"kind": "unknown"}),
    ("null", {"kind": "unknown"}),
    ("[]", {"kind": "unknown"}),
    (json.dumps({"dir_info": {"editable": "false"}}), {"kind": "unknown"}),
    (json.dumps({"archive_info": {"hash": "sha256=" + "a" * 64}}), {"kind": "archive", "sha256": "a" * 64}),
    (json.dumps({"url": "https://example.org"}), {"kind": "unknown"}),
])
def test_the_runtime_record_says_where_each_package_came_from(direct_url, expected):
    from os_eval.evaluate import _source
    assert _source(_FakeDistribution(direct_url)) == expected


@pytest.mark.parametrize("url, expected", [
    ("https://example.org:bad/path", None), ("https://[bad/path", None),
    ("git+file://host/home/local", None), ("C:/home/local", None),
    ("https://user@[::1]:8443/repo?x=1#fragment", "https://[::1]:8443/repo"),
])
def test_public_source_url(url, expected):
    from os_eval.evaluate import _source
    source = _source(_FakeDistribution(json.dumps({"url": url, "vcs_info": {"vcs": "git"}})))
    assert source["url"] == expected


def test_the_runtime_record_names_a_source_for_every_package(plain):
    runtime = plain["runtime"]
    assert set(runtime["sources"]) == set(runtime["packages"])
    installed = metadata.distribution("os-optics").read_text("direct_url.json")
    vcs = json.loads(installed).get("vcs_info") if installed else None
    if vcs:  # the sibling-main track: the exact commit, since main keeps the release's version number
        assert runtime["sources"]["os-optics"]["commit"] == vcs["commit_id"]
    else:
        source = runtime["sources"]["os-optics"]
        assert source is None or source["kind"] in ("local_directory", "archive")
