import yaml

from governor import audit


def test_agent_check_pass(tmp_path):
    """Audit should pass when agent.md sections are present."""
    content = """
Simplicity Rubric
Testing Rules
Documentation Rules
Evidence Rules
PR Review Checklist
"""
    path = tmp_path / "agent.md"
    path.write_text(content)
    result = audit.check_agent(path)
    assert result.status == "PASS"


def test_task_check_pass(tmp_path):
    """Audit should pass for a minimal valid task file."""
    task = tmp_path / "tasks"
    task.mkdir()
    (task / "SELF-GOVERN.md").write_text(
        """---
task_id: SELF-GOVERN
title: t
risk_level: medium
allowed_paths: []
forbidden_paths: []
required_gates: []
optional_gates: []
acceptance_criteria: [ok]
outputs: {}
---
body
"""
    )
    result = audit.check_task(task / "SELF-GOVERN.md")
    assert result.status == "PASS"


def test_workflow_check_detects_job(tmp_path):
    """Audit should detect a valid governor job in workflow YAML."""
    wf = tmp_path / "governor.yml"
    data = {
        "on": {"pull_request": {"types": ["opened"]}},
        "jobs": {
            "governor": {
                "env": {"PYTHONHASHSEED": "0"},
                "steps": [
                    {"uses": "actions/setup-python@v5", "with": {"python-version": "3.11.7"}},
                    {
                        "run": (
                            "python -m governor.run "
                            "--base-sha ${{ github.event.pull_request.base.sha }} "
                            "--head-sha ${{ github.event.pull_request.head.sha }}"
                        )
                    },
                    {
                        "uses": "actions/upload-artifact@v4",
                        "with": {"path": ".governor/evidence/*.json"},
                    },
                ],
            }
        },
    }
    wf.write_text(yaml.safe_dump(data))
    results = audit.check_workflow(wf)
    status = {r.name: r.status for r in results}
    assert status["workflow:governor_run"] == "PASS"
    assert status["workflow:artifacts"] == "PASS"


def test_renderer_checks():
    """Audit should validate template renderer behavior."""
    results = audit.check_renderer()
    status = {r.name: r.status for r in results}
    assert status["render:basic"] == "PASS"
    assert status["render:default"] == "PASS"
    assert status["render:undefined"] == "PASS"
    assert status["render:blocked"] == "PASS"
