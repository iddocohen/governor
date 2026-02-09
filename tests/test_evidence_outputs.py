import json
import os

from governor.diff import DiffResult
from governor.evidence import new_run_id, write_evidence
from governor.gates import GateResult
from governor.outputs import OutputStore
from governor.policy import PolicyResult
from governor.tasks import Task


def _make_task() -> Task:
    """Return a minimal Task for evidence tests."""
    return Task(
        task_id="T-1",
        title="",
        risk_level="low",
        allowed_paths=[],
        forbidden_paths=[],
        required_gates=[],
        optional_gates=[],
        acceptance_criteria=[],
        outputs={},
        max_function_lines=None,
        body="",
    )


def _make_diff() -> DiffResult:
    """Return a minimal DiffResult for evidence tests."""
    return DiffResult(
        changed_files=["f.py"],
        total_added=1,
        total_removed=0,
        changed_lines={"f.py": {1}},
    )


def _write_evidence(tmp_path):
    """Write evidence and return its path and data."""
    evidence_dir = tmp_path / ".governor" / "evidence"
    os.makedirs(evidence_dir, exist_ok=True)
    path = write_evidence(
        task=_make_task(),
        diff=_make_diff(),
        policy=PolicyResult(passed=True, reasons=[], warnings=[]),
        gates=[GateResult("tests", "pytest", 0, "ok", "")],
        render_events=[],
        outputs_path="/tmp/outputs.json",
        run_id=new_run_id(),
    )
    with open(path, encoding="utf-8") as f:
        return path, json.load(f)


def test_output_store_roundtrip(tmp_path):
    """Output store should persist run_id and task outputs."""
    store_path = tmp_path / "outputs.json"
    store = OutputStore.load(str(store_path))
    store.set_run_id("run123")
    store.update_task_outputs("T-1", {"value": 1})
    store.save()

    reloaded = OutputStore.load(str(store_path))
    assert reloaded.outputs["T-1"]["value"] == 1
    assert reloaded.run_id == "run123"


def test_write_evidence(tmp_path):
    """Evidence bundles should include required schema fields."""
    path, data = _write_evidence(tmp_path)
    assert path.endswith(".json")
    assert os.path.join(".governor", "evidence") in path
    required_fields = {
        "schema_version",
        "run_id",
        "task",
        "diff",
        "policy",
        "gates",
        "render_events",
        "outputs_path",
        "environment",
    }
    missing = required_fields - data.keys()
    assert not missing, f"Evidence missing fields: {', '.join(sorted(missing))}"
    assert data["schema_version"] == 1
    assert data["task"]["task_id"] == "T-1"
    assert data["outputs_path"] == "/tmp/outputs.json"
    assert "changed_files" in data["diff"]
    assert "total_added" in data["diff"]
    assert "total_removed" in data["diff"]
    assert "total_lines" in data["diff"]
    assert data["environment"]["python"]
