from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .config import load_config
from .diff import compute_diff
from .evidence import new_run_id, write_evidence
from .gates import run_gates
from .outputs import OutputStore
from .policy import evaluate_policy
from .render import TemplateError, render_template
from .tasks import TaskParseError, load_task


class GovernorError(RuntimeError):
    pass


def _resolve_shas(base: str | None, head: str | None) -> tuple[str, str]:
    base_sha = base or os.environ.get("GITHUB_BASE_SHA")
    head_sha = head or os.environ.get("GITHUB_HEAD_SHA")
    if not base_sha or not head_sha:
        event_path = os.environ.get("GITHUB_EVENT_PATH")
        if event_path and os.path.exists(event_path):
            try:
                with open(event_path, encoding="utf-8") as f:
                    payload = json.load(f)
                pr = payload.get("pull_request") or {}
                base_sha = base_sha or pr.get("base", {}).get("sha")
                head_sha = head_sha or pr.get("head", {}).get("sha")
            except Exception:
                pass
    if not base_sha or not head_sha:
        raise GovernorError(
            "Base and head SHAs are required. Provide --base-sha/--head-sha or set GitHub env vars."
        )
    return base_sha, head_sha


def _render_texts(
    items: list[str], context: dict[str, Any], events: list[dict[str, Any]]
) -> list[str]:
    rendered_items: list[str] = []
    for text in items:
        try:
            rendered, event = render_template(text, context)
            events.append({"template": event.template, "variables": event.variables})
            rendered_items.append(rendered)
        except TemplateError as exc:
            raise GovernorError(str(exc)) from exc
    return rendered_items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agentic PR Governor")
    parser.add_argument("--task", required=True, help="Path to task markdown file")
    parser.add_argument("--base-sha", help="Base commit SHA")
    parser.add_argument("--head-sha", help="Head commit SHA")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Render templates using stored outputs without running gates",
    )
    args = parser.parse_args(argv)

    try:
        task = load_task(args.task)
        config = load_config()
        outputs = OutputStore.load()
        run_id = new_run_id()
        render_events: list[dict[str, Any]] = []
        context = {"outputs": outputs.outputs}

        # Render task body and acceptance criteria to exercise interpolation
        _render_texts([task.body], context, render_events)
        _render_texts(task.acceptance_criteria, context, render_events)

        if args.render_only:
            return 0

        base_sha, head_sha = _resolve_shas(args.base_sha, args.head_sha)

        diff = compute_diff(base_sha, head_sha, repo_root=args.repo_root)
        policy = evaluate_policy(task, diff, config, repo_root=args.repo_root)

        gate_results: list[Any] = []
        gates_passed = True
        if policy.passed:
            gate_results, gates_passed = run_gates(
                task.required_gates, config.gates, args.repo_root
            )

        # Render and record any outputs specified in task front matter before saving
        rendered_outputs: dict[str, Any] = {}
        for key, value in task.outputs.items():
            if isinstance(value, str):
                rendered_value, event = render_template(value, context)
                render_events.append({"template": event.template, "variables": event.variables})
                rendered_outputs[key] = rendered_value
            else:
                rendered_outputs[key] = value

        outputs.set_run_id(run_id)
        outputs.update_task_outputs(task.task_id, rendered_outputs)
        outputs.save()

        evidence_path = write_evidence(
            task=task,
            diff=diff,
            policy=policy,
            gates=gate_results,
            render_events=render_events,
            outputs_path=outputs.path,
            run_id=run_id,
        )

        overall_passed = policy.passed and gates_passed
        if not overall_passed:
            print(f"Governor failed. Evidence: {evidence_path}")
            return 1
        print(f"Governor passed. Evidence: {evidence_path}")
        return 0
    except (GovernorError, TaskParseError, TemplateError) as exc:
        print(f"Governor error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
