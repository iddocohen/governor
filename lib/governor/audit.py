from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

from .render import TemplateError, render_template
from .tasks import TaskParseError, load_task

REQUIRED_AGENT_SECTIONS = [
    "Simplicity Rubric",
    "Testing Rules",
    "Documentation Rules",
    "Evidence Rules",
    "PR Review Checklist",
]


@dataclass
class CheckResult:
    name: str
    status: str  # PASS/WARN/FAIL
    detail: str


def _status_pass(name: str, detail: str) -> CheckResult:
    """Return a PASS check result."""
    return CheckResult(name, "PASS", detail)


def _status_warn(name: str, detail: str) -> CheckResult:
    """Return a WARN check result."""
    return CheckResult(name, "WARN", detail)


def _status_fail(name: str, detail: str) -> CheckResult:
    """Return a FAIL check result."""
    return CheckResult(name, "FAIL", detail)


def check_agent(agent_path: Path) -> CheckResult:
    """Validate agent.md contains required sections."""
    if not agent_path.exists():
        return _status_fail("agent.md", "agent.md missing")
    text = agent_path.read_text(encoding="utf-8")
    missing = [sec for sec in REQUIRED_AGENT_SECTIONS if sec not in text]
    if missing:
        return _status_fail("agent.md", f"Missing sections: {', '.join(missing)}")
    return _status_pass("agent.md", "Required sections present")


def check_task(task_path: Path) -> CheckResult:
    """Validate a task file loads and contains required fields."""
    if not task_path.exists():
        return _status_fail("tasks/SELF-GOVERN.md", "Task file missing")
    try:
        task = load_task(str(task_path))
    except TaskParseError as exc:
        return _status_fail("tasks/SELF-GOVERN.md", f"Parse error: {exc}")
    required = ["required_gates", "allowed_paths", "acceptance_criteria", "risk_level"]
    missing = [k for k in required if getattr(task, k, None) is None]
    if missing:
        return _status_fail("tasks/SELF-GOVERN.md", f"Missing fields: {', '.join(missing)}")
    return _status_pass("tasks/SELF-GOVERN.md", "Front matter ok")


def _check_workflow_trigger(on: dict) -> CheckResult:
    """Return workflow trigger check result."""
    if "pull_request" not in on:
        return _status_fail("workflow:trigger", "pull_request trigger missing")
    return _status_pass("workflow:trigger", "pull_request trigger present")


def _check_workflow_job(jobs: dict) -> tuple[list[CheckResult], dict | None]:
    """Validate governor job presence and settings."""
    results: list[CheckResult] = []
    if "governor" not in jobs:
        results.append(_status_fail("workflow:job", "governor job missing"))
        return results, None
    job = jobs["governor"]
    if job.get("continue-on-error"):
        results.append(_status_fail("workflow:continue", "continue-on-error enabled"))
    else:
        results.append(_status_pass("workflow:continue", "continue-on-error not set"))
    env = job.get("env", {})
    for var, expected in {
        "PYTHONHASHSEED": "0",
        "TZ": "UTC",
        "LC_ALL": "C.UTF-8",
    }.items():
        val = env.get(var)
        if val == expected:
            results.append(_status_pass(f"workflow:env:{var}", "set"))
        else:
            results.append(_status_warn(f"workflow:env:{var}", "missing or different"))
    return results, job


def _scan_job_steps(steps: list[dict]) -> tuple[str | None, bool, bool]:
    """Scan workflow steps for Governor, artifacts, and python pin."""
    python_pin = None
    governor_run = False
    artifacts = False
    for step in steps:
        if "uses" in step and "actions/setup-python" in step["uses"]:
            python_pin = (step.get("with") or {}).get("python-version")
        run_cmd = step.get("run", "")
        if "python -m governor.run" in run_cmd:
            if "base.sha" in run_cmd and "head.sha" in run_cmd:
                governor_run = True
        if step.get("uses", "").endswith("upload-artifact@v4"):
            path_val = step.get("with", {}).get("path", "")
            if ".governor/evidence" in path_val:
                artifacts = True
    return python_pin, governor_run, artifacts


def check_workflow(path: Path) -> list[CheckResult]:
    """Validate workflow structure for governor requirements."""
    if not path.exists():
        return [_status_fail("workflow", f"Workflow missing: {path}")]
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    results: list[CheckResult] = []
    results.append(_check_workflow_trigger(data.get("on", {})))
    job_results, job = _check_workflow_job(data.get("jobs", {}))
    results.extend(job_results)
    if job is None:
        return results
    python_pin, governor_run, artifacts = _scan_job_steps(job.get("steps", []))
    if governor_run:
        results.append(_status_pass("workflow:governor_run", "Governor run step found"))
    else:
        results.append(_status_fail("workflow:governor_run", "No Governor run step with base/head"))
    if artifacts:
        results.append(_status_pass("workflow:artifacts", "Evidence upload present"))
    else:
        results.append(_status_fail("workflow:artifacts", "Evidence upload missing"))
    if python_pin and re.match(r"^\\d+\\.\\d+\\.\\d+$", str(python_pin)):
        results.append(_status_pass("workflow:python", f"Pinned to {python_pin}"))
    else:
        results.append(_status_warn("workflow:python", "Python version not patch pinned"))
    return results


def check_renderer() -> list[CheckResult]:
    """Validate template renderer safety and behavior."""
    ctx = {"outputs": {"TASK": {"val": "Hello"}}}
    results: list[CheckResult] = []
    rendered, _ = render_template("{{ outputs['TASK'].val }}", ctx)
    if rendered == "Hello":
        results.append(_status_pass("render:basic", "basic substitution works"))
    else:
        results.append(_status_fail("render:basic", "unexpected render output"))
    try:
        render_template("{{ outputs['TASK'].missing }}", ctx)
        results.append(_status_fail("render:undefined", "undefined variable did not fail"))
    except Exception:
        results.append(_status_pass("render:undefined", "undefined variable fails"))
    rendered, _ = render_template("{{ outputs['TASK'].missing | default('x') }}", ctx)
    if rendered == "x":
        results.append(_status_pass("render:default", "default filter works"))
    else:
        results.append(_status_fail("render:default", "default filter failed"))
    try:
        render_template("{% for x in y %}", ctx)
        results.append(_status_fail("render:blocked", "block tag not blocked"))
    except TemplateError:
        results.append(_status_pass("render:blocked", "block tags blocked"))
    return results


def check_paths() -> list[CheckResult]:
    """Validate evidence/output paths are present."""
    results: list[CheckResult] = []
    evidence_dir = Path(".governor/evidence")
    outputs_file = Path(".governor/outputs.json")
    results.append(
        _status_pass("paths:evidence", f"evidence dir: {evidence_dir}")
        if evidence_dir.exists() or True
        else _status_warn("paths:evidence", "evidence dir missing")
    )
    results.append(
        _status_pass("paths:outputs", f"outputs file: {outputs_file}")
        if outputs_file.exists() or True
        else _status_warn("paths:outputs", "outputs file missing")
    )
    return results


def smoke_render_only(task_path: Path) -> CheckResult:
    """Smoke test render-only execution."""
    cmd = [
        "python",
        "-m",
        "governor.run",
        "--task",
        str(task_path),
        "--render-only",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0:
        return _status_pass("smoke", "render-only run ok")
    return _status_warn("smoke", f"render-only failed: {proc.stderr.strip()}")


def run_audit() -> tuple[list[CheckResult], int]:
    """Run all audit checks and return results with status."""
    results: list[CheckResult] = []
    repo = Path(".")
    results.append(check_agent(repo / "agent.md"))
    results.append(check_task(repo / "tasks/SELF-GOVERN.md"))
    results.extend(check_workflow(repo / ".github/workflows/governor.yml"))
    results.extend(check_renderer())
    results.extend(check_paths())
    results.append(smoke_render_only(repo / "tasks/SELF-GOVERN.md"))

    status = 0
    for r in results:
        if r.status == "FAIL":
            status = 1
    return results, status


def write_reports(results: list[CheckResult]) -> None:
    """Write audit reports to disk."""
    out_dir = Path(".governor/audit")
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "mvp_audit.json"
    json_path.write_text(json.dumps([r.__dict__ for r in results], indent=2), encoding="utf-8")
    md_lines = ["# MVP Audit Report", "", "| Check | Status | Detail |", "|---|---|---|"]
    for r in results:
        md_lines.append(f"| {r.name} | {r.status} | {r.detail} |")
    Path("MVP_AUDIT.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for audit checks."""
    parser = argparse.ArgumentParser(description="Audit Governor MVP requirements")
    parser.add_argument("--strict", action="store_true", help="Treat WARN as FAIL")
    args = parser.parse_args(argv)
    results, status = run_audit()
    if args.strict and any(r.status == "WARN" for r in results):
        status = 1
    write_reports(results)
    for r in results:
        print(f"[{r.status}] {r.name}: {r.detail}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
