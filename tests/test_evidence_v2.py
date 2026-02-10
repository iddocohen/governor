import json
from pathlib import Path

from governor.evidence import EvidenceInputs, GateResult, write_evidence
from governor.tasks import Task


def test_evidence_schema_v2(tmp_path, monkeypatch):
    """Test case."""
    monkeypatch.chdir(tmp_path)
    task = Task(
        version=1,
        task_id="SELF-GOVERN",
        title="Self-Govern the Governor repository",
        intent="self_dogfood",
        acceptance_criteria=["a"],
        body="body",
    )
    inputs = EvidenceInputs(
        task=task,
        profile="governor_self",
        base_sha="base",
        head_sha="head",
        scope_include=["a"],
        scope_exclude=["b"],
        policies={"diff_budgets": {}},
        required_gates=["format"],
        gate_results=[
            GateResult(
                name="format",
                kind="shell",
                cmd="black --check .",
                status="pass",
                duration_ms=1,
                stdout_tail="",
                stderr_tail="",
            )
        ],
    )
    path = write_evidence(inputs, decision="pass", run_id="run-123")
    data = json.loads(Path(path).read_text())
    assert data["schema_version"] == 2
    assert data["run_id"] == "run-123"
    assert data["task"]["id"] == "SELF-GOVERN"
    assert data["profile"] == "governor_self"
    assert data["gates"]["required"] == ["format"]
    result = data["gates"]["results"][0]
    assert result["name"] == "format"
    assert result["status"] == "pass"
