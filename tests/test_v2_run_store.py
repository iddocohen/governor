"""Tests for v2 run storage and index updates."""

from __future__ import annotations

import json
from pathlib import Path

from governor.v2.config import default_config
from governor.v2.module import GateDefinition, ModuleDefinition
from governor.v2.run import run
from governor.v2.store import GovernorStore


def test_run_writes_run_dir_summary_and_index(tmp_path: Path) -> None:
    """Run should persist immutable artifacts and append one run index entry."""
    (tmp_path / "src").mkdir(parents=True)
    (tmp_path / "src" / "sample.py").write_text("print('ok')\n", encoding="utf-8")

    store = GovernorStore(tmp_path)
    store.ensure_layout()

    config = default_config()
    config["include_globs"] = ["src/**"]
    config["exclude_globs"] = []
    config["gate_order"] = ["budgets"]

    module = ModuleDefinition(
        schema_version=1,
        module_name="python",
        gates={
            "budgets": GateDefinition(
                gate_id="budgets",
                kind="python",
                command=[],
                runner="budget",
                structured_output={"format": "json", "source": "inline"},
                pass_when={},
            )
        },
        diagnostics=[],
    )

    summary, _line = run(
        repo_root=tmp_path,
        store=store,
        config=config,
        module=module,
        targets=["src"],
    )
    run_id = summary["run_id"]
    run_dir = store.run_dir(run_id)

    assert run_dir.exists()
    assert (run_dir / "summary.json").exists()
    assert (run_dir / "evidence.json").exists()
    assert (run_dir / "diagnostics.json").exists()
    assert (run_dir / "gates" / "budgets.meta.json").exists()
    assert (run_dir / "gates" / "budgets.out.gz").exists()

    lines = (
        (tmp_path / ".governor" / "index" / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    )
    assert len(lines) == 1
    index_entry = json.loads(lines[0])
    assert index_entry["run_id"] == run_id
    assert index_entry["schema_version"] == 2
    assert summary["baseline_run_id"] is None
    assert index_entry["baseline_run_id"] is None
