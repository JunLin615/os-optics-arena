"""The CI planner and gate (tools/ci_plan.py). Standard library only: the plan job runs this file with --noconftest."""

import ast
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_plan", ROOT / "tools" / "ci_plan.py")
ci_plan = importlib.util.module_from_spec(spec)
sys.modules["ci_plan"] = ci_plan
spec.loader.exec_module(ci_plan)


def outputs(*changes):
    return ci_plan.select(list(changes)).outputs()


NOTHING = {"evaluator": "false", "tests": "", "reproduce": "false", "cases": "", "sibling-main": "false"}
FULL = {"evaluator": "true", "tests": "all", "reproduce": "true", "cases": "all", "sibling-main": "false"}
EVERYTHING = dict(FULL, **{"sibling-main": "true"})


@pytest.mark.parametrize("path", ["README.md", "docs/ci.md", "docs/osdes/scoring.md", "ROADMAP.md", "LICENSE",
                                  ".github/pull_request_template.md", "docs/reviews/a1-stage-report.md",
                                  "tools/check.py", ".gitignore"])
def test_documentation_and_foundation_only_paths_run_only_foundation(path):
    assert outputs(("M", path)) == NOTHING


def test_no_changed_files_runs_only_foundation():
    assert outputs() == NOTHING


@pytest.mark.parametrize("path", ["os_eval/scoring.py", "os_eval/new_module.py", "challenges/a1-dev-achromat/challenge.json",
                                  "data/osdes/materials-dev.json", "seasons/2027-S1/season.json", "pytest.ini",
                                  "tests/conftest.py", "tests/reference_trace.py", ".gitattributes"])
def test_evaluator_inputs_run_the_full_pinned_suite_and_replay(path):
    assert outputs(("M", path)) == FULL


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", ".github/workflows/new.yml", "tools/ci_plan.py",
                                  "versions.lock.json", "requirements/runtime-py312-linux-x86_64.txt",
                                  "requirements/test-py312.txt"])
def test_ci_and_pinned_stack_changes_run_everything(path):
    assert outputs(("M", path)) == EVERYTHING


@pytest.mark.parametrize("path", ["Makefile", "tools/new_tool.py", "src/thing.py", "fixtures/b2/x.json",
                                  "fixtures/a1/new.json", "tests/data/input.json", "tests/__init__.py",
                                  ".github/CODEOWNERS"])
def test_unknown_paths_fail_safe_to_the_full_pinned_suite_and_replay(path):
    assert outputs(("A", path)) == FULL


def test_a_test_file_runs_alone():
    assert outputs(("M", "tests/test_geometry.py")) == dict(NOTHING, evaluator="true", tests="tests/test_geometry.py")


def test_two_test_files_run_together():
    got = outputs(("M", "tests/test_geometry.py"), ("A", "tests/test_new_thing.py"))
    assert got["tests"] == "tests/test_geometry.py tests/test_new_thing.py"
    assert got["reproduce"] == "false"


def test_a_deleted_test_file_runs_the_whole_suite():
    assert outputs(("D", "tests/test_geometry.py")) == dict(NOTHING, evaluator="true", tests="all")


def test_a_test_file_with_an_unusual_name_runs_the_whole_suite():
    assert outputs(("A", "tests/test_x;rm -rf.py"))["tests"] == "all"


def test_the_sibling_main_installer_runs_its_tests_and_sibling_main():
    got = outputs(("M", "tools/install_sibling_main.py"))
    assert got == dict(NOTHING, evaluator="true", tests="tests/test_install_sibling_main.py", **{"sibling-main": "true"})


def test_the_replay_tool_replays_every_case():
    assert outputs(("M", "tools/reproduce_a1.py")) == dict(NOTHING, reproduce="true", cases="all")


def test_the_fixture_builder_runs_the_tests_that_use_it():
    got = outputs(("M", "tools/build_fixtures.py"))
    assert got["tests"] == "tests/test_fixtures.py tests/test_measure.py" and got["reproduce"] == "false"


@pytest.mark.parametrize("path, cases", [
    ("fixtures/a1/singlet/project.json", "singlet"),
    ("fixtures/a1/long-efl/prescription.csv", "long-efl"),
    ("fixtures/a1/achromat/project.json", "achromat claimed"),
    ("fixtures/a1/claimed/submission.json", "achromat claimed"),
])
def test_a_replay_fixture_replays_its_case_and_runs_every_test(path, cases):
    assert outputs(("M", path)) == dict(FULL, cases=cases)


@pytest.mark.parametrize("path, cases", [("fixtures/a1/expected/singlet.json", "singlet"),
                                         ("fixtures/a1/expected/claimed.json", "achromat claimed")])
def test_an_expected_breakdown_replays_its_case_only(path, cases):
    assert outputs(("M", path)) == dict(NOTHING, reproduce="true", cases=cases)


def test_an_unknown_expected_breakdown_is_full():
    assert outputs(("A", "fixtures/a1/expected/new-case.json")) == FULL


def test_a_test_only_fixture_runs_every_test_without_replay():
    assert outputs(("M", "fixtures/a1/rear-stop/project.json")) == dict(FULL, reproduce="false", cases="")


def test_the_fixture_notice_runs_its_test():
    assert outputs(("M", "fixtures/a1/README.md"))["tests"] == "tests/test_fixtures.py"


def test_a_broad_change_absorbs_narrow_ones():
    assert outputs(("M", "docs/ci.md"), ("M", "tests/test_geometry.py"), ("M", "os_eval/cost.py")) == FULL


def test_renames_and_copies_report_both_paths():
    text = "R100\0docs/old.md\0os_eval/new.py\0C075\0os_eval/a.py\0os_eval/b.py\0M\0README.md\0D\0tests/test_x.py\0"
    changes = ci_plan.parse_name_status(text)
    assert changes == [("D", "docs/old.md"), ("A", "os_eval/new.py"), ("M", "os_eval/a.py"), ("A", "os_eval/b.py"),
                       ("M", "README.md"), ("D", "tests/test_x.py")]


def test_a_rename_from_code_to_docs_still_runs_the_suite():
    changes = ci_plan.parse_name_status("R100\0os_eval/cost.py\0docs/cost.md\0")
    assert ci_plan.select(changes).outputs() == FULL


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def test_plan_lists_renames_and_deletions_from_git(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "os_eval").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "os_eval" / "cost.py").write_text("x = 1\n" * 20)
    (repo / "docs" / "gone.md").write_text("gone\n")
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=ci@example.invalid", "-c", "user.name=ci", "add", ".")
    _git(repo, "-c", "user.email=ci@example.invalid", "-c", "user.name=ci", "commit", "-qm", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", "os_eval/cost.py", "docs/cost.md")
    _git(repo, "rm", "-q", "docs/gone.md")
    _git(repo, "-c", "user.email=ci@example.invalid", "-c", "user.name=ci", "commit", "-qm", "head")
    monkeypatch.setattr(ci_plan, "ROOT", repo)
    assert sorted(ci_plan.changed(base, "HEAD")) == [("A", "docs/cost.md"), ("D", "docs/gone.md"),
                                                     ("D", "os_eval/cost.py")]
    assert ci_plan.plan("pull_request", base, "HEAD").outputs() == FULL


@pytest.mark.parametrize("event", ["push", "schedule", "workflow_dispatch"])
def test_events_other_than_a_pull_request_run_everything(event):
    assert ci_plan.plan(event, None, None).outputs() == EVERYTHING


def test_unlistable_changes_run_everything(tmp_path, monkeypatch):
    monkeypatch.setattr(ci_plan, "ROOT", tmp_path)  # not a Git repository
    assert ci_plan.plan("pull_request", "a" * 40, "b" * 40).outputs() == EVERYTHING
    assert ci_plan.plan("pull_request", None, None).outputs() == EVERYTHING


def needs(plan="success", foundation="success", selected=("evaluator",), **results):
    out = {job: ("true" if job in selected else "false") for job in ci_plan.JOBS}
    jobs = {"plan": {"result": plan, "outputs": out}, "foundation": {"result": foundation}}
    for job in ci_plan.JOBS:
        jobs[job] = {"result": results.get(job.replace("-", "_"), "success" if job in selected else "skipped")}
    return jobs


def test_gate_passes_when_every_selected_job_passed():
    assert ci_plan.gate(needs()) == []
    assert ci_plan.gate(needs(selected=ci_plan.JOBS)) == []
    assert ci_plan.gate(needs(selected=())) == []


def test_dispatch_checks_are_independent_and_all_jobs_reach_the_summary():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8").split("\njobs:\n")[1]
    jobs = dict(re.findall(r"^  ([\w-]+):\n((?:    .*\n|\n)*)", workflow, re.M))
    for job in ci_plan.JOBS:
        assert "needs:" not in jobs[job]
        assert f"if: inputs.suite == 'full' || inputs.suite == '{job}'" in jobs[job]
    dependencies = re.search(r"needs: \[(.*?)\]", jobs["ci-gate"])[1].split(", ")
    assert set(dependencies) == set(jobs) - {"ci-gate"}
    output = ci_plan.job_summary(needs(plan="failure") | {"extra": {"result": "success"}}, "evaluator")
    assert "| evaluator | requested | success |" in output
    assert "| reproduce | omitted | skipped |" in output
    assert "| plan | always | failure |" in output
    assert "| extra | unclassified | success |" in output


def test_narrow_test_selection_has_no_cross_imports():
    for path in (ROOT / "tests").rglob("test_*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else [alias.name for alias in node.names]
            else:
                continue
            for name in names:
                root = name.split(".")[0]
                assert root not in ("tools", "tests") and not root.startswith("test_"), (path, name)


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_gate_fails_when_a_selected_job_did_not_pass(result):
    assert ci_plan.gate(needs(evaluator=result)) == [f"evaluator: selected but {result}"]


def test_gate_fails_when_a_selected_job_is_missing():
    jobs = needs(selected=("evaluator", "reproduce"))
    del jobs["reproduce"]
    assert ci_plan.gate(jobs) == ["reproduce: selected but missing"]


@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_gate_fails_when_the_planner_did_not_succeed(result):
    assert ci_plan.gate(needs(plan=result)) == [f"plan: {result}"]


def test_gate_fails_without_a_plan_or_its_outputs():
    assert ci_plan.gate({}) == ["plan: missing"]
    jobs = needs()
    jobs["plan"]["outputs"] = {}
    assert len(ci_plan.gate(jobs)) == len(ci_plan.JOBS)


def test_gate_fails_when_foundation_failed():
    assert ci_plan.gate(needs(foundation="failure")) == ["foundation: failure"]


def test_gate_fails_when_an_unselected_job_failed():
    assert ci_plan.gate(needs(sibling_main="failure")) == ["sibling-main: not selected but failure"]


def test_gate_command_reads_the_needs_context(monkeypatch, capsys):
    monkeypatch.setenv("NEEDS", json.dumps(needs(reproduce="cancelled", selected=("reproduce",))))
    assert ci_plan.main(["gate"]) == 1
    monkeypatch.setenv("NEEDS", json.dumps(needs()))
    assert ci_plan.main(["gate"]) == 0


def test_plan_command_writes_github_outputs(tmp_path, monkeypatch):
    output, summary = tmp_path / "out", tmp_path / "summary"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert ci_plan.main(["plan", "--event", "schedule"]) == 0
    assert output.read_text().splitlines() == [f"{k}={v}" for k, v in EVERYTHING.items()]
    assert "CI selection" in summary.read_text()


def test_every_tracked_file_has_a_deliberate_rule():
    """A new top-level kind of file should get its own rule rather than silently fall back to the full run."""
    tracked = _git(ROOT, "ls-files").splitlines() if (ROOT / ".git").exists() else []
    unmatched = [p for p in tracked if not any(ci_plan.fnmatch.fnmatchcase(p, pat) for pat, _ in ci_plan.RULES)]
    assert unmatched == []


def test_replay_cases_match_the_replay_tool():
    source = (ROOT / "tools" / "reproduce_a1.py").read_text()
    assert tuple(re.findall(r'^    "([a-z0-9-]+)": FIXTURES', source, re.M)) == ci_plan.CASES
