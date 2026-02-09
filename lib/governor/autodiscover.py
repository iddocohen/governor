from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from pathlib import Path

TASK_LABEL_PREFIX = "govern:"
TASK_ID_PATTERN = re.compile(r"^[A-Z0-9]+-\d+$")
SLASH_CMD_PATTERN = re.compile(r"^/govern\s+([A-Za-z0-9._\-/]+)\s*$")


def parse_labels(labels: Iterable[str]) -> str | None:
    """Return lexicographically smallest task id from govern:* labels, else None."""
    candidates = []
    for name in labels:
        if not name.startswith(TASK_LABEL_PREFIX):
            continue
        task_id = name[len(TASK_LABEL_PREFIX) :].strip()
        if TASK_ID_PATTERN.fullmatch(task_id):
            candidates.append(task_id)
    if not candidates:
        return None
    return sorted(candidates)[0]


def parse_comment(body: str) -> str | None:
    """Parse /govern command and return task id if valid."""
    match = SLASH_CMD_PATTERN.match(body.strip())
    if not match:
        return None
    candidate = match.group(1)
    # Allow either plain task id or tasks/<id>.md
    if candidate.endswith(".md"):
        candidate = Path(candidate).stem
    candidate = candidate.split("/")[-1]
    if not TASK_ID_PATTERN.fullmatch(candidate):
        return None
    return candidate


def resolve_task_path(task_id: str, tasks_dir: str = "tasks", repo_root: str = ".") -> Path:
    """Resolve a task id to a Markdown path under tasks_dir, enforcing containment."""
    base = Path(repo_root).resolve()
    task_path = (base / tasks_dir / f"{task_id}.md").resolve()
    tasks_root = (base / tasks_dir).resolve()
    if not str(task_path).startswith(str(tasks_root)):
        raise ValueError("Task path escapes tasks directory")
    if not task_path.exists():
        raise FileNotFoundError(f"Task file not found: {task_path}")
    return task_path


def _load_event(path: str) -> dict:
    """Load GitHub event payload JSON."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _from_labels(event: dict, tasks_dir: str, default_task: str | None, repo_root: str) -> Path:
    """Select task from PR labels or default."""
    labels = [lbl.get("name", "") for lbl in event.get("pull_request", {}).get("labels", [])]
    task_id = parse_labels(labels)
    if task_id is None:
        if default_task:
            return Path(default_task)
        raise SystemExit("No govern:* label found and no default task configured")
    return resolve_task_path(task_id, tasks_dir, repo_root)


def _from_comment(event: dict, tasks_dir: str, repo_root: str) -> Path:
    """Select task from a PR comment body."""
    issue = event.get("issue") or {}
    if "pull_request" not in issue:
        raise SystemExit("Comment is not on a pull request")
    body = (event.get("comment") or {}).get("body", "")
    task_id = parse_comment(body or "")
    if task_id is None:
        raise SystemExit("No /govern command found in comment")
    return resolve_task_path(task_id, tasks_dir, repo_root)


def main(argv: list[str] | None = None) -> int:
    """CLI entry for task autodiscovery."""
    parser = argparse.ArgumentParser(description="Governor task autodiscovery")
    parser.add_argument("--mode", choices=["labels", "comment"], required=True)
    parser.add_argument("--event-path", required=True)
    parser.add_argument("--tasks-dir", default="tasks")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--default-task", help="Fallback task path when no label found")
    args = parser.parse_args(argv)

    event = _load_event(args.event_path)
    if args.mode == "labels":
        path = _from_labels(event, args.tasks_dir, args.default_task, args.repo_root)
    else:
        path = _from_comment(event, args.tasks_dir, args.repo_root)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
