"""Duplicate folder diagnostics."""

from __future__ import annotations

from typing import Any

from governor.diagnostics.duplication_utils import hash_text, normalize_text
from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary


def _changed_dirs(changed_files: list[str]) -> set[str]:
    dirs: set[str] = set()
    for path in changed_files:
        parts = path.split("/")
        for idx in range(1, len(parts)):
            dirs.add("/".join(parts[:idx]))
    return dirs


def _directory_fingerprints(file_hashes: dict[str, str], min_files: int) -> dict[str, str]:
    dir_entries: dict[str, list[tuple[str, str]]] = {}
    for path, file_hash in file_hashes.items():
        parts = path.split("/")
        for idx in range(1, len(parts)):
            dir_path = "/".join(parts[:idx])
            rel_path = "/".join(parts[idx:])
            dir_entries.setdefault(dir_path, []).append((rel_path, file_hash))

    fingerprints: dict[str, str] = {}
    for dir_path, entries in dir_entries.items():
        if len(entries) < min_files:
            continue
        entries_sorted = sorted(entries)
        payload = "|".join(f"{rel}:{file_hash}" for rel, file_hash in entries_sorted)
        fingerprints[dir_path] = hash_text(payload)
    return fingerprints


def _file_hashes(snapshot: dict[str, str]) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(snapshot):
        normalized = normalize_text(snapshot[path])
        if not normalized:
            continue
        hashes[path] = hash_text(normalized)
    return hashes


def _duplicate_folder_candidates(
    head_dirs: dict[str, str],
    base_dirs: dict[str, str],
    changed_dirs: set[str],
) -> list[tuple[str, str]]:
    by_fingerprint: dict[str, list[str]] = {}
    for dir_path, fingerprint in head_dirs.items():
        by_fingerprint.setdefault(fingerprint, []).append(dir_path)

    duplicates: list[tuple[str, str]] = []
    for fingerprint, dirs in sorted(by_fingerprint.items()):
        if len(dirs) < 2:
            continue
        base_dirs_for_fp = {d for d, fp in base_dirs.items() if fp == fingerprint}
        head_dirs_sorted = sorted(dirs)
        if base_dirs_for_fp and set(head_dirs_sorted).issubset(base_dirs_for_fp):
            continue
        if not any(dir_path in changed_dirs for dir_path in head_dirs_sorted):
            continue
        primary = next(
            (dir_path for dir_path in head_dirs_sorted if dir_path in changed_dirs),
            head_dirs_sorted[0],
        )
        other = next(dir_path for dir_path in head_dirs_sorted if dir_path != primary)
        duplicates.append((primary, other))
    return duplicates


def collect_duplicate_folder_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate folders introduced in the diff."""
    min_files = int(settings.get("min_files", 2))
    severity = str(settings.get("severity", "warn"))

    head_dirs = _directory_fingerprints(_file_hashes(snapshot), min_files)
    base_dirs = _directory_fingerprints(_file_hashes(base_snapshot), min_files)
    changed_dirs = _changed_dirs(diff.changed_files)

    diagnostics: list[Diagnostic] = []
    for primary, other in _duplicate_folder_candidates(head_dirs, base_dirs, changed_dirs):
        diagnostics.append(
            Diagnostic(
                code="GOV_DUPLICATE_FOLDER",
                severity=severity,
                category="maintainability",
                message=f"Duplicate folder content: {primary} matches {other}",
                fix="Remove or consolidate the duplicated folder contents.",
                location=DiagnosticLocation(path=primary, line=1, column=1),
                evidence=["duplicate_folder"],
            )
        )
    return diagnostics
