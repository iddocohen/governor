"""Tests for v2 config export/import commands and run profile override."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from governor.v2.commands import export_config, import_config, init, run_command
from governor.v2.config import load_config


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
