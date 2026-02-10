from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass(frozen=True)
class DiagnosticLocation:
    """Source location for a diagnostic."""

    path: str
    line: int | None = None
    column: int | None = None


@dataclasses.dataclass(frozen=True)
class Diagnostic:
    """Compiler-like diagnostic emitted by Governor."""

    code: str
    severity: str
    category: str
    message: str
    fix: str
    location: DiagnosticLocation | None = None
    evidence: list[str] = dataclasses.field(default_factory=list)

    def key(self) -> tuple[Any, ...]:
        """Return a stable key for regression filtering."""
        if self.location:
            return (
                self.code,
                self.location.path,
                self.location.line or 0,
                self.location.column or 0,
                self.message,
            )
        return (self.code, "", 0, 0, self.message)

    def sort_key(self) -> tuple[Any, ...]:
        """Return a stable sort key for output ordering."""
        if self.location:
            return (
                self.location.path,
                self.location.line or 0,
                self.location.column or 0,
                self.code,
                self.message,
            )
        return ("", 0, 0, self.code, self.message)


@dataclasses.dataclass(frozen=True)
class DiagnosticsSummary:
    """Counts for diagnostic severities."""

    errors: int
    warnings: int
    infos: int


@dataclasses.dataclass(frozen=True)
class RiskSignals:
    """Risk signals computed from churn/entropy."""

    total_changed_lines: int
    files_changed: int
    entropy: float
    churn_by_file: dict[str, int]
    dirs_touched: int | None = None
