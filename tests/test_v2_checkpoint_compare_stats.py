"""Tests for v2 checkpoint, compare, and stats commands."""

from __future__ import annotations

import json
from pathlib import Path

from governor.v2.commands import checkpoint, compare, stats
from governor.v2.fs import write_json
from governor.v2.store import GovernorStore


def _write_summary(
    store: GovernorStore,
    run_id: str,
    *,
    errors: int,
    warnings: int,
    diagnostics_items: list[dict[str, object]] | None = None,
) -> None:
    run_dir = store.run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "schema_version": 2,
        "run_id": run_id,
        "timestamp_utc": "2026-01-01T00:00:00+00:00",
        "module_name": "python",
        "diagnostics_profile": "default",
        "decision": "fail" if errors else "pass",
        "targets": ["src/mod.py"],
        "counts": {"errors": errors, "warnings": warnings, "info": 0},
        "gates": {
            "pass": 1,
            "fail": 0 if errors == 0 else 1,
            "results": [
                {
                    "gate_id": "ruff",
                    "status": "fail" if errors else "pass",
                    "exit_code": 1 if errors else 0,
                    "duration_ms": 12,
                }
            ],
        },
        "budgets": {
            "actual": {"files_changed": 1, "lines_added": 10 + errors, "lines_deleted": 0},
        },
    }
    write_json(run_dir / "summary.json", summary)
    write_json(
        run_dir / "evidence.json",
        {
            "schema_version": 2,
            "diff": {
                "changed_files": ["src/mod.py"],
                "total_added": 10 + errors,
                "total_removed": 0,
            },
        },
    )
    write_json(run_dir / "diagnostics.json", {"items": diagnostics_items or []})
    write_json(
        run_dir / "gates" / "ruff.meta.json",
        {
            "schema_version": 2,
            "gate_id": "ruff",
            "status": "fail" if errors else "pass",
            "exit_code": 1 if errors else 0,
            "duration_ms": 12,
            "cmd": ["ruff", "check", "--output-format", "json", "src/mod.py"],
            "cwd": str(store.layout.root.parent),
        },
    )

    store.append_run_summary(
        {
            "schema_version": 2,
            "run_id": run_id,
            "timestamp_utc": summary["timestamp_utc"],
            "module_name": "python",
            "diagnostics_profile": "default",
            "decision": summary["decision"],
            "errors": errors,
            "warnings": warnings,
            "info": 0,
            "gates_pass": summary["gates"]["pass"],
            "gates_fail": summary["gates"]["fail"],
        }
    )


def test_checkpoint_persists_atomically_and_compare_uses_summaries(tmp_path: Path) -> None:
    """Ensure checkpoint mapping persists and compare reads summary-only data."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_a = "20260101T000000Z_aaaaaaa"
    run_b = "20260101T010000Z_bbbbbbb"
    _write_summary(store, run_a, errors=2, warnings=1)
    _write_summary(store, run_b, errors=1, warnings=3)

    message = checkpoint(tmp_path, "good", run_a)
    assert "good" in message

    compare_text = compare(tmp_path, "good", run_b)
    assert "errors_delta: -1" in compare_text
    assert "warnings_delta: 2" in compare_text

    # Compare should not require raw gate files.
    assert "lines_added_delta" in compare_text

    checkpoints = json.loads((tmp_path / ".governor" / "index" / "checkpoints.json").read_text())
    assert checkpoints == {"good": run_a}


def test_stats_table_and_detail_are_stable(tmp_path: Path) -> None:
    """Ensure stats output ordering and detail rendering are deterministic."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_a = "20260101T000000Z_aaaaaaa"
    run_b = "20260101T010000Z_bbbbbbb"
    _write_summary(store, run_a, errors=0, warnings=1)
    _write_summary(store, run_b, errors=1, warnings=0)
    checkpoint(tmp_path, "baseline", run_a)
    checkpoint(tmp_path, "good", run_b)

    table = stats(tmp_path, None)
    lines = table.splitlines()
    assert lines[0].startswith("Runs: 2")
    assert lines[1].startswith("run_id")
    assert "checkpoint" in lines[1]
    assert "labels" in lines[1]
    assert run_a in table
    assert run_b in table
    assert f"{run_a}" in table and "yes" in table and "baseline" in table
    assert f"{run_b}" in table and "yes" in table and "good" in table

    detail = stats(tmp_path, run_b)
    assert detail.splitlines()[0] == "Run Details"
    assert f"run_id: {run_b}" in detail
    assert "checkpoint: yes" in detail
    assert "labels: good" in detail
    assert "counts: errors=1 warnings=0 info=0" in detail
    assert "gate_results:" in detail
    assert "diagnostics_total: 0" in detail


def test_stats_table_colorizes_decision_rows_when_enabled(tmp_path: Path) -> None:
    """`stats(..., color=True)` should color pass/fail rows based on decision column."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_pass = "20260101T000000Z_aaaaaaa"
    run_fail = "20260101T010000Z_bbbbbbb"
    _write_summary(store, run_pass, errors=0, warnings=0)
    _write_summary(store, run_fail, errors=1, warnings=0)

    table = stats(tmp_path, None, color=True)
    assert "\x1b[32m" in table
    assert "\x1b[31m" in table


def test_stats_detail_includes_diagnostic_locations_and_messages(tmp_path: Path) -> None:
    """`stats <run_id>` should render diagnostic code, severity, location, and message."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_id = "20260101T000000Z_abc1234"
    _write_summary(
        store,
        run_id,
        errors=1,
        warnings=1,
        diagnostics_items=[
            {
                "code": "GOV_FILE_LENGTH",
                "severity": "error",
                "category": "complexity",
                "message": "File too long",
                "fix": "Split file into smaller modules.",
                "location": {"path": "src/mod.py", "line": 12, "column": 4},
                "evidence": ["src/mod.py"],
            },
            {
                "code": "GOV_RUFF_F401",
                "severity": "warn",
                "category": "ruff",
                "message": "Unused import",
                "fix": "Remove the unused import.",
                "location": {"path": "src/mod.py", "line": 1, "column": 1},
                "evidence": [],
            },
        ],
    )

    detail = stats(tmp_path, run_id)
    assert detail.splitlines()[0] == "Run Details"
    assert "gate_results:" in detail
    assert "diagnostics_total: 2" in detail
    assert "GOV_FILE_LENGTH" in detail
    assert "src/mod.py:12:4" in detail
    assert "File too long" in detail
    assert "GOV_RUFF_F401" in detail
    assert "src/mod.py:1:1" in detail


def test_stats_delete_removes_run_artifacts_and_checkpoint_labels(tmp_path: Path) -> None:
    """`stats --delete` should remove the run from index/store and detach labels."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_a = "20260101T000000Z_aaaaaaa"
    run_b = "20260101T010000Z_bbbbbbb"
    _write_summary(store, run_a, errors=0, warnings=1)
    _write_summary(store, run_b, errors=1, warnings=0)
    checkpoint(tmp_path, "baseline", run_a)
    checkpoint(tmp_path, "keep", run_b)

    message = stats(tmp_path, None, delete_ref="baseline")
    assert f"Deleted stats for run_id: {run_a}" in message
    assert "Removed checkpoint labels: baseline" in message

    remaining = stats(tmp_path, None)
    assert run_a not in remaining
    assert run_b in remaining
    assert "keep" in remaining

    checkpoints = json.loads((tmp_path / ".governor" / "index" / "checkpoints.json").read_text())
    assert checkpoints == {"keep": run_b}
    assert not (store.run_dir(run_a)).exists()


def test_stats_delete_with_glob_pattern_removes_multiple_runs(tmp_path: Path) -> None:
    """`stats --delete <glob>` should remove all matching run ids."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_a = "20260101T000000Z_abc1234"
    run_b = "20260102T000000Z_abc1234"
    run_c = "20260103T000000Z_fffffff"
    _write_summary(store, run_a, errors=0, warnings=1)
    _write_summary(store, run_b, errors=1, warnings=0)
    _write_summary(store, run_c, errors=0, warnings=0)
    checkpoint(tmp_path, "a", run_a)
    checkpoint(tmp_path, "b", run_b)
    checkpoint(tmp_path, "c", run_c)

    message = stats(tmp_path, None, delete_ref="*_abc1234")
    assert "Deleted runs: 2" in message
    assert f"- {run_a} | labels_removed=a" in message
    assert f"- {run_b} | labels_removed=b" in message

    remaining = stats(tmp_path, None)
    assert run_a not in remaining
    assert run_b not in remaining
    assert run_c in remaining

    checkpoints = json.loads((tmp_path / ".governor" / "index" / "checkpoints.json").read_text())
    assert checkpoints == {"c": run_c}


def test_stats_delete_glob_can_match_checkpoint_labels(tmp_path: Path) -> None:
    """Glob delete should support checkpoint-label pattern matching as well."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_a = "20260101T000000Z_aaaaaaa"
    run_b = "20260102T000000Z_bbbbbbb"
    _write_summary(store, run_a, errors=0, warnings=1)
    _write_summary(store, run_b, errors=0, warnings=0)
    checkpoint(tmp_path, "release-good", run_a)
    checkpoint(tmp_path, "keep", run_b)

    message = stats(tmp_path, None, delete_ref="release-*")
    assert "Deleted runs: 1" in message
    assert f"- {run_a} | labels_removed=release-good" in message

    remaining = stats(tmp_path, None)
    assert run_a not in remaining
    assert run_b in remaining


def test_stats_delete_prunes_empty_run_month_and_year_dirs(tmp_path: Path) -> None:
    """Deleting the last run in a month should remove empty month/year folders."""
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    run_id = "20260101T000000Z_aaaaaaa"
    _write_summary(store, run_id, errors=0, warnings=0)

    run_dir = store.run_dir(run_id)
    month_dir = run_dir.parent
    year_dir = month_dir.parent
    assert run_dir.exists()
    assert month_dir.exists()
    assert year_dir.exists()

    message = stats(tmp_path, None, delete_ref=run_id)
    assert f"Deleted stats for run_id: {run_id}" in message

    assert not run_dir.exists()
    assert not month_dir.exists()
    assert not year_dir.exists()
