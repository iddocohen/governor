"""Filesystem-backed run store for Governor v2."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from governor.v2.fs import (
    V2Error,
    append_jsonl,
    atomic_write_json,
    atomic_write_text,
    ensure_dir,
    read_json,
)


@dataclass(frozen=True)
class StoreLayout:
    """Resolved `.governor` layout paths."""

    root: Path
    config: Path
    index_dir: Path
    runs_index: Path
    checkpoints: Path
    runs_dir: Path


class StoreError(V2Error):
    """Store-specific failure."""


class GovernorStore:
    """Manage log-structured run data under `.governor/`."""

    def __init__(self, repo_root: Path) -> None:
        """Resolve store layout paths for a repository root."""
        root = repo_root / ".governor"
        self.layout = StoreLayout(
            root=root,
            config=root / "config.json",
            index_dir=root / "index",
            runs_index=root / "index" / "runs.jsonl",
            checkpoints=root / "index" / "checkpoints.json",
            runs_dir=root / "runs",
        )

    def ensure_layout(self) -> None:
        """Create required store directories and index files."""
        ensure_dir(self.layout.root)
        ensure_dir(self.layout.index_dir)
        ensure_dir(self.layout.runs_dir)
        if not self.layout.runs_index.exists():
            self.layout.runs_index.write_text("", encoding="utf-8")
        if not self.layout.checkpoints.exists():
            atomic_write_json(self.layout.checkpoints, {})

    def run_id(self) -> str:
        """Return sortable run id `<UTCtimestamp>_<suffix>`."""
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        suffix = self._git_short_sha() or secrets.token_hex(4)
        return f"{timestamp}_{suffix}"

    def _git_short_sha(self) -> str | None:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=self.layout.root.parent,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return None
        value = (proc.stdout or "").strip()
        if not value:
            return None
        return value

    def run_dir(self, run_id: str) -> Path:
        """Resolve immutable run directory for run id."""
        if len(run_id) < 6:
            raise StoreError(f"Invalid run id: {run_id}")
        year = run_id[0:4]
        month = run_id[4:6]
        return self.layout.runs_dir / year / month / run_id

    def create_run_dir(self, run_id: str) -> tuple[Path, Path]:
        """Create temporary run dir and return (temp, final) paths."""
        final_dir = self.run_dir(run_id)
        ensure_dir(final_dir.parent)
        temp_dir = Path(tempfile.mkdtemp(prefix=f".tmp-{run_id}-", dir=str(final_dir.parent)))
        return temp_dir, final_dir

    def finalize_run_dir(self, temp_dir: Path, final_dir: Path) -> None:
        """Atomically publish the run directory."""
        if final_dir.exists():
            raise StoreError(f"Run directory already exists: {final_dir}")
        os.replace(temp_dir, final_dir)

    def append_run_summary(self, summary: dict[str, Any]) -> None:
        """Append one run summary line to the runs index."""
        append_jsonl(self.layout.runs_index, summary)

    def _rewrite_run_index(self, entries: list[dict[str, Any]]) -> None:
        lines = [json.dumps(entry, sort_keys=True, separators=(",", ":")) for entry in entries]
        content = ("\n".join(lines) + "\n") if lines else ""
        atomic_write_text(self.layout.runs_index, content)

    def load_run_index(self) -> list[dict[str, Any]]:
        """Read all run index entries."""
        if not self.layout.runs_index.exists():
            return []
        entries: list[dict[str, Any]] = []
        with self.layout.runs_index.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                payload = json.loads(line)
                if isinstance(payload, dict):
                    entries.append(payload)
        entries.sort(key=lambda item: str(item.get("run_id", "")))
        return entries

    def latest_run_id(self) -> str | None:
        """Return latest run id from index."""
        entries = self.load_run_index()
        if not entries:
            return None
        return str(entries[-1].get("run_id"))

    def _load_checkpoints(self) -> dict[str, str]:
        if not self.layout.checkpoints.exists():
            return {}
        raw = read_json(self.layout.checkpoints)
        return {str(key): str(value) for key, value in raw.items()}

    def _save_checkpoints(self, checkpoints: dict[str, str]) -> None:
        ordered = {key: checkpoints[key] for key in sorted(checkpoints)}
        atomic_write_json(self.layout.checkpoints, ordered)

    def set_checkpoint(self, label: str, run_id: str) -> None:
        """Set a checkpoint label to run_id atomically."""
        checkpoints = self._load_checkpoints()
        checkpoints[label] = run_id
        self._save_checkpoints(checkpoints)

    def resolve_run_ref(self, ref: str) -> str:
        """Resolve a label or run id to an existing run id."""
        checkpoints = self._load_checkpoints()
        run_id = checkpoints.get(ref, ref)
        summary_path = self.run_dir(run_id) / "summary.json"
        if not summary_path.exists():
            raise StoreError(f"Unknown run reference: {ref}")
        return run_id

    def load_summary(self, run_id: str) -> dict[str, Any]:
        """Load a run summary by id."""
        path = self.run_dir(run_id) / "summary.json"
        if not path.exists():
            raise StoreError(f"Run summary not found: {run_id}")
        return read_json(path)

    def load_evidence(self, run_id: str) -> dict[str, Any]:
        """Load run evidence payload when available."""
        path = self.run_dir(run_id) / "evidence.json"
        if not path.exists():
            return {}
        return read_json(path)

    def load_diagnostics(self, run_id: str) -> list[dict[str, Any]]:
        """Load diagnostics list for a run."""
        path = self.run_dir(run_id) / "diagnostics.json"
        if not path.exists():
            return []
        payload = read_json(path)
        items = payload.get("items")
        if not isinstance(items, list):
            return []
        return [dict(item) for item in items if isinstance(item, dict)]

    def load_gate_meta(self, run_id: str) -> list[dict[str, Any]]:
        """Load all gate metadata entries for a run in deterministic order."""
        gates_dir = self.run_dir(run_id) / "gates"
        if not gates_dir.exists():
            return []
        entries: list[dict[str, Any]] = []
        for path in sorted(gates_dir.glob("*.meta.json")):
            payload = read_json(path)
            payload.setdefault("gate_id", path.name.replace(".meta.json", ""))
            entries.append(payload)
        return entries

    def checkpoints(self) -> dict[str, str]:
        """Return current checkpoint map."""
        return self._load_checkpoints()

    def delete_run(self, ref: str) -> tuple[str, list[str]]:
        """Delete a run from index/store and detach any checkpoint labels."""
        run_id = self.resolve_run_ref(ref)
        run_dir = self.run_dir(run_id)
        if run_dir.exists():
            shutil.rmtree(run_dir)
            self._prune_empty_run_dirs(run_dir.parent)

        entries = self.load_run_index()
        kept = [entry for entry in entries if str(entry.get("run_id")) != run_id]
        self._rewrite_run_index(kept)

        checkpoints = self._load_checkpoints()
        removed_labels = [label for label, rid in checkpoints.items() if rid == run_id]
        for label in removed_labels:
            checkpoints.pop(label, None)
        self._save_checkpoints(checkpoints)
        return run_id, sorted(removed_labels)

    def _prune_empty_run_dirs(self, start_dir: Path) -> None:
        """Remove empty run month/year directories up to `.governor/runs`."""
        current = start_dir
        runs_root = self.layout.runs_dir
        while current != runs_root:
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent
