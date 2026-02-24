"""Tests for v2 config export/import commands and run profile override."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from governor.v2.commands import export_config, import_config, init, run_command
from governor.v2.config import load_config
from governor.v2.fs import write_json
from governor.v2.store import GovernorStore


def test_export_import_config_roundtrip(tmp_path: Path) -> None:
    """Round-trip exported config through import and verify persisted value."""
    init(tmp_path)

    exported = export_config(tmp_path, None)
    payload = json.loads(exported)
    payload["top_n_per_category"] = 3

    custom_path = tmp_path / "custom-config.json"
    custom_path.write_text(json.dumps(payload), encoding="utf-8")

    message = import_config(tmp_path, "custom-config.json")
    assert "Imported" in message

    loaded = load_config(tmp_path / ".governor" / "config.json")
    assert loaded["top_n_per_category"] == 3


def test_run_profile_override_is_ephemeral(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`run --profile` should override profile for one run without persisting config."""
    init(tmp_path)
    before = load_config(tmp_path / ".governor" / "config.json")
    assert before["diagnostics_profile"] == "default"

    captured_profile = {"value": None}

    def fake_run(**kwargs):
        config = kwargs["config"]
        captured_profile["value"] = config["diagnostics_profile"]
        assert kwargs.get("baseline_run_id") is None
        return (
            {
                "run_id": "20260101T000000Z_abc1234",
                "decision": "pass",
            },
            "0 errors, 0 warnings, 0 info",
        )

    monkeypatch.setattr("governor.v2.commands.run", fake_run)
    run_command(tmp_path, ["."], profile="strict")

    assert captured_profile["value"] == "strict"
    after = load_config(tmp_path / ".governor" / "config.json")
    assert after["diagnostics_profile"] == "default"


def test_run_profile_override_rejects_unknown_profile(tmp_path: Path) -> None:
    """`run --profile` should fail for unknown profile names."""
    init(tmp_path)
    with pytest.raises(RuntimeError, match="Unknown diagnostics profile 'nope'"):
        run_command(tmp_path, ["."], profile="nope")


def test_run_baseline_resolves_label_to_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`run --baseline <label>` should resolve checkpoint label to run id."""
    init(tmp_path)
    store = GovernorStore(tmp_path)
    store.ensure_layout()

    baseline_run_id = "20260101T000000Z_base123"
    run_dir = store.run_dir(baseline_run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(
        run_dir / "summary.json",
        {
            "schema_version": 2,
            "run_id": baseline_run_id,
            "baseline_run_id": None,
            "timestamp_utc": "2026-01-01T00:00:00+00:00",
            "module_name": "python",
            "diagnostics_profile": "strict",
            "decision": "pass",
            "targets": ["src/app.py"],
            "counts": {"errors": 0, "warnings": 0, "info": 0},
            "gates": {"pass": 3, "fail": 0, "results": []},
            "budgets": {"actual": {"files_changed": 1, "lines_added": 1, "lines_deleted": 0}},
            "coverage": {"percent": 80.0, "mode": "min", "threshold": 55.0, "passed": True},
        },
    )
    write_json(
        run_dir / "evidence.json",
        {
            "schema_version": 2,
            "run_id": baseline_run_id,
            "head_sha": "abcdef123456",
        },
    )
    write_json(run_dir / "diagnostics.json", {"items": []})
    store.append_run_summary(
        {
            "schema_version": 2,
            "run_id": baseline_run_id,
            "baseline_run_id": None,
            "timestamp_utc": "2026-01-01T00:00:00+00:00",
            "module_name": "python",
            "diagnostics_profile": "strict",
            "decision": "pass",
            "errors": 0,
            "warnings": 0,
            "info": 0,
            "gates_pass": 3,
            "gates_fail": 0,
            "coverage_percent": 80.0,
        }
    )
    store.set_checkpoint("base", baseline_run_id)

    captured = {"baseline": None}

    def fake_run(**kwargs):
        captured["baseline"] = kwargs.get("baseline_run_id")
        return (
            {
                "run_id": "20260101T000001Z_head123",
                "decision": "pass",
            },
            "0 errors, 0 warnings, 0 info",
        )

    monkeypatch.setattr("governor.v2.commands.run", fake_run)
    run_command(tmp_path, ["."], baseline="base")

    assert captured["baseline"] == baseline_run_id
