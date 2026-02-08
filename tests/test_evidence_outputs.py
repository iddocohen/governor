import json
import os

from governor.diff import DiffResult
from governor.evidence import write_evidence, new_run_id
from governor.gates import GateResult
from governor.policy import PolicyResult
from governor.tasks import Task
from governor.outputs import OutputStore


def test_output_store_roundtrip(tmp_path):
    store_path = tmp_path / "outputs.json"
    store = OutputStore.load(str(store_path))
    store.set_run_id("run123")
    store.update_task_outputs("T-1", {"value": 1})
    store.save()

    reloaded = OutputStore.load(str(store_path))
    assert reloaded.outputs["T-1"]["value"] == 1
    assert reloaded.run_id == "run123"


def test_write_evidence(tmp_path):
    evidence_dir = tmp_path / ".governor" / "evidence"
    os.makedirs(evidence_dir, exist_ok=True)

    task = Task(
        task_id="T-1",
        title="",
        risk_level="low",
        allowed_paths=[],
        forbidden_paths=[],
        required_gates=[],
        acceptance_criteria=[],
        outputs={},
        body="",
    )
    diff = DiffResult(changed_files=["f.py"], total_added=1, total_removed=0)
    policy = PolicyResult(passed=True, reasons=[])
    gates = [GateResult("tests", "pytest", 0, "ok", "")]
    run_id = new_run_id()

    path = write_evidence(
        task=task,
        diff=diff,
        policy=policy,
        gates=gates,
        render_events=[],
        outputs_path="/tmp/outputs.json",
        run_id=run_id,
    )
    assert path.endswith(".json")
    data = json.loads(open(path, "r", encoding="utf-8").read())
    assert data["schema_version"] == 1
    assert data["task"]["task_id"] == "T-1"
    assert data["environment"]["python"]
