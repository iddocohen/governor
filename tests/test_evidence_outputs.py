import json
import os

from governor.diff import DiffResult
from governor.evidence import EvidenceInputs, new_run_id, write_evidence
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
        max_files_changed=None,
        max_lines_changed=None,
        max_lines_added=None,
        max_lines_removed=None,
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


def _write_evidence(tmp_path, run_id, retention=None):
    """Write evidence and return its path and data."""
    evidence_dir = tmp_path / ".governor" / "evidence"
    os.makedirs(evidence_dir, exist_ok=True)
    inputs = EvidenceInputs(
        task=_make_task(),
        diff=_make_diff(),
        policy=PolicyResult(passed=True, reasons=[], warnings=[]),
        gates=[GateResult("tests", "pytest", 0, "ok", "")],
        render_events=[],
        outputs_path="/tmp/outputs.json",
        run_id=run_id,
    )
    path = write_evidence(inputs, retention=retention, evidence_dir=str(evidence_dir))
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
    path, data = _write_evidence(tmp_path, new_run_id())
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


def test_evidence_retention_max_total(tmp_path):
    """Retention should keep only the newest evidence bundles."""
    retention = {"enabled": True, "max_total": 2}
    run_ids = ["20200101T000000Z", "20200101T000001Z", "20200101T000002Z"]
    for run_id in run_ids:
        _write_evidence(tmp_path, run_id, retention=retention)
    evidence_dir = tmp_path / ".governor" / "evidence"
    names = sorted(p.name for p in evidence_dir.glob("*.json"))
    assert len(names) == 2
    remaining = {name.rsplit(".", 2)[1] for name in names}
    assert remaining == set(run_ids[-2:])


def test_evidence_retention_max_per_task(tmp_path):
    """Retention should enforce per-task limits."""
    retention = {"enabled": True, "max_per_task": 1}
    run_ids = ["20200101T000000Z", "20200101T000001Z", "20200101T000002Z"]
    for run_id in run_ids:
        _write_evidence(tmp_path, run_id, retention=retention)
    evidence_dir = tmp_path / ".governor" / "evidence"
    names = sorted(p.name for p in evidence_dir.glob("*.json"))
    assert len(names) == 1
    remaining = {name.rsplit(".", 2)[1] for name in names}
    assert remaining == {run_ids[-1]}
