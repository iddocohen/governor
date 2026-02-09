from __future__ import annotations

import os
import warnings
from pathlib import Path

import yaml

from governor.config import load_config
from governor.outputs import OUTPUTS_PATH
from governor.tasks import load_task_from_registry

REQUIRED_AGENT_SECTIONS = [
    "Simplicity Rubric",
    "Testing Rules",
    "Documentation Rules",
    "Evidence Rules",
    "PR Review Checklist",
]


def test_agent_md_sections_present():
    """agent.md must include the required governance sections."""
    path = Path("agent.md")
    assert path.exists(), "agent.md missing"
    text = path.read_text(encoding="utf-8")
    missing = [section for section in REQUIRED_AGENT_SECTIONS if section not in text]
    assert not missing, f"agent.md missing sections: {', '.join(missing)}"


def test_self_govern_task_registry():
    """SELF-GOVERN must be defined in governor.yaml and load from registry."""
    config = load_config()
    assert "SELF-GOVERN" in (config.tasks or {}), "SELF-GOVERN missing from task registry"
    task = load_task_from_registry("SELF-GOVERN", config, repo_root=".")
    assert task.task_id == "SELF-GOVERN"
    assert task.title
    assert task.risk_level
    assert isinstance(task.allowed_paths, list)
    assert isinstance(task.required_gates, list)
    assert isinstance(task.acceptance_criteria, list)
    body_path = (config.tasks or {}).get("SELF-GOVERN", {}).get("body_path")
    assert body_path, "SELF-GOVERN missing body_path"
    body_text = Path(body_path).read_text(encoding="utf-8")
    assert body_text.strip(), "SELF-GOVERN body is empty"
    assert not body_text.startswith("---\n"), "Task body must not include front matter"


def test_output_store_default_path():
    """Output store path must remain the standard location."""
    assert OUTPUTS_PATH == os.path.join(".governor", "outputs.json")


def test_dev_requirements_install_package():
    """Dev requirements should install Governor in editable mode."""
    path = Path("requirements-dev.txt")
    assert path.exists(), "requirements-dev.txt missing"
    lines: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            continue
        lines.append(stripped)
    assert "-e ." in lines


def test_required_gates_configured():
    """Config must include black, ruff, and pytest gates."""
    config = load_config()
    assert "format" in config.gates
    assert "black" in config.gates["format"]
    assert "lint" in config.gates
    assert "ruff" in config.gates["lint"]
    assert "tests" in config.gates
    assert "pytest" in config.gates["tests"]
    assert "doc_public_symbols" in config.gates
    assert "slop_diff_heuristics" in config.gates


def test_self_govern_includes_anti_slop_gates():
    """SELF-GOVERN should require the anti-slop gates."""
    config = load_config()
    task = load_task_from_registry("SELF-GOVERN", config, repo_root=".")
    assert "doc_public_symbols" in task.required_gates
    assert "slop_diff_heuristics" in task.required_gates


def _load_workflow(path: Path) -> dict:
    """Load a workflow YAML file."""
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _extract_on(data: dict) -> dict | list | str:
    """Extract the workflow trigger section."""
    if "on" in data:
        return data["on"]
    if True in data:  # YAML 1.1 treats "on" as True
        return data[True]
    return {}


def _has_pr_trigger(on_section: dict | list | str) -> bool:
    """Return True if pull_request trigger is configured."""
    result = False
    if isinstance(on_section, str):
        result = on_section == "pull_request"
    elif isinstance(on_section, list):
        result = "pull_request" in on_section
    elif isinstance(on_section, dict):
        result = "pull_request" in on_section
    return result


def _job_has_governor_run(job: dict) -> bool:
    """Return True if a job runs governor.run."""
    for step in job.get("steps", []):
        if "run" in step and "governor.run" in step["run"]:
            return True
    return False


def _normalize_paths(value) -> list[str]:
    """Normalize artifact path declarations to a list."""
    if value is None:
        return []
    paths: list[str]
    if isinstance(value, list):
        paths = [str(v) for v in value if v]
    elif isinstance(value, str):
        paths = [line.strip() for line in value.splitlines() if line.strip()]
    else:
        paths = [str(value)]
    return paths


def _pick_governor_job_name(jobs: dict) -> str | None:
    """Pick the governor job name from the workflow jobs."""
    if "governor" in jobs:
        return "governor"
    for name, job in jobs.items():
        if _job_has_governor_run(job):
            return name
    return None


def _find_governor_job(workflows: list[Path]) -> tuple[Path, str, dict] | None:
    """Locate the governor job in pull_request workflows."""
    for wf_path in workflows:
        data = _load_workflow(wf_path)
        if not _has_pr_trigger(_extract_on(data)):
            continue
        jobs = data.get("jobs", {})
        if not jobs:
            continue
        job_name = _pick_governor_job_name(jobs)
        if job_name is None:
            continue
        return wf_path, job_name, jobs[job_name]
    return None


def _has_evidence_upload(steps: list[dict]) -> bool:
    """Return True if evidence and outputs artifacts are uploaded."""
    has_evidence = False
    has_outputs = False
    for step in steps:
        uses = str(step.get("uses", ""))
        if not uses.endswith("upload-artifact@v4"):
            continue
        paths = _normalize_paths((step.get("with") or {}).get("path"))
        if any(".governor/evidence" in p for p in paths):
            has_evidence = True
        if any(".governor/outputs.json" in p for p in paths):
            has_outputs = True
    return has_evidence and has_outputs


def _has_base_head_inputs(governor_cmd: str, job: dict) -> bool:
    """Return True if base/head SHAs are provided to Governor."""
    if "--base-sha" in governor_cmd and "--head-sha" in governor_cmd:
        return True
    env = {}
    env.update(job.get("env", {}))
    for step in job.get("steps", []):
        env.update(step.get("env", {}))
    return "GITHUB_BASE_SHA" in env and "GITHUB_HEAD_SHA" in env


def _has_self_govern_task(governor_cmd: str, run_cmds: list[str]) -> bool:
    """Return True if SELF-GOVERN is selected by task or default."""
    if "SELF-GOVERN" in governor_cmd:
        return True
    for cmd in run_cmds:
        if "governor.autodiscover" in cmd and "--default-task" in cmd:
            if "tasks/SELF-GOVERN.md" in cmd:
                return True
    return False


def _warn_if_missing_env(job: dict, wf_path: Path) -> None:
    """Warn if determinism environment variables are missing."""
    env = job.get("env", {})
    expected = {
        "PYTHONHASHSEED": "0",
        "TZ": "UTC",
        "LC_ALL": "C.UTF-8",
    }
    for var, expected_value in expected.items():
        if env.get(var) != expected_value:
            warnings.warn(
                f"{wf_path} governor job missing determinism env {var}={expected_value}",
                stacklevel=2,
            )


def test_governor_workflow_dogfoods_and_uploads():
    """CI workflow should self-govern and upload evidence artifacts."""
    wf_dir = Path(".github/workflows")
    assert wf_dir.exists(), ".github/workflows missing"
    workflows = sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml")))
    assert workflows, "No workflow files found"

    found = _find_governor_job(workflows)
    assert found, "No pull_request workflow running Governor found"
    wf_path, job_name, job = found
    if job_name != "governor":
        warnings.warn(
            f"{wf_path} uses job '{job_name}' instead of 'governor'",
            stacklevel=2,
        )
    assert not job.get("continue-on-error"), "governor job must not continue-on-error"

    steps = job.get("steps", [])
    run_cmds = [step.get("run", "") for step in steps if "run" in step]
    governor_cmd = next((cmd for cmd in run_cmds if "governor.run" in cmd), "")
    assert governor_cmd, f"{wf_path} governor job missing governor.run step"
    assert _has_base_head_inputs(
        governor_cmd, job
    ), f"{wf_path} governor run missing base/head SHA inputs"
    assert _has_self_govern_task(
        governor_cmd, run_cmds
    ), f"{wf_path} governor run missing SELF-GOVERN task selection"
    assert _has_evidence_upload(steps), f"{wf_path} missing evidence upload step"
    _warn_if_missing_env(job, wf_path)
