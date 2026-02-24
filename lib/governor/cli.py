"""CLI entrypoint for Governor v2 filesystem-backed workflows."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from governor.v2.commands import (
    checkpoint,
    compare,
    export_config,
    import_config,
    init,
    run_command,
    show_config,
    stats,
)
from governor.v2.config import ConfigValidationError
from governor.v2.fs import V2Error
from governor.v2.terminal import color_enabled


def _normalize_help_aliases(argv: list[str]) -> list[str]:
    """Translate help aliases to '--help' for ergonomic CLI help discovery."""
    if not argv:
        return []

    if argv[0] == "help":
        if len(argv) == 1:
            return ["--help"]
        return _normalize_help_aliases([*argv[1:], "--help"])

    normalized = ["--help" if token == "?" else token for token in argv]
    if normalized[-1] == "help":
        normalized[-1] = "--help"
    return normalized


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Governor v2")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Initialize .governor store")
    init_parser.set_defaults(command="init")

    run_parser = subparsers.add_parser("run", help="Run module gates + diagnostics")
    run_parser.add_argument("targets", nargs="*", help="Paths or globs to evaluate")
    run_parser.add_argument(
        "--profile",
        help="Override diagnostics profile for this run (for example: minimal/default/strict)",
    )
    run_parser.add_argument(
        "--baseline",
        help="Baseline run id or checkpoint label for baseline-aware checks",
    )
    run_parser.set_defaults(command="run")

    checkpoint_parser = subparsers.add_parser("checkpoint", help="Create/update a checkpoint label")
    checkpoint_parser.add_argument("label", help="Checkpoint label")
    checkpoint_parser.add_argument("--run", dest="run_id", help="Run id or label to map")
    checkpoint_parser.set_defaults(command="checkpoint")

    compare_parser = subparsers.add_parser("compare", help="Compare two run summaries")
    compare_parser.add_argument("x", help="Left run id or label")
    compare_parser.add_argument("y", help="Right run id or label")
    compare_parser.set_defaults(command="compare")

    stats_parser = subparsers.add_parser("stats", help="Show run stats")
    stats_parser.add_argument("ref", nargs="?", help="Optional run id or label")
    stats_parser.add_argument(
        "view",
        nargs="?",
        help="Optional literal 'detail' to explicitly request expanded run details",
    )
    stats_parser.add_argument(
        "--delete",
        dest="delete_ref",
        metavar="REF",
        help="Delete stats/artifacts by run id, checkpoint label, or glob pattern",
    )
    stats_parser.set_defaults(command="stats")

    config_parser = subparsers.add_parser("config", help="Show effective Governor configuration")
    config_parser.set_defaults(command="config")

    export_parser = subparsers.add_parser("export", help="Export resources")
    export_sub = export_parser.add_subparsers(dest="export_target", required=True)
    export_config_parser = export_sub.add_parser("config", help="Export config.json")
    export_config_parser.add_argument("--output", help="Output path (defaults to stdout)")
    export_config_parser.set_defaults(command="export_config")

    import_parser = subparsers.add_parser("import", help="Import resources")
    import_sub = import_parser.add_subparsers(dest="import_target", required=True)
    import_config_parser = import_sub.add_parser("config", help="Import config.json")
    import_config_parser.add_argument("path", help="Path to JSON config")
    import_config_parser.set_defaults(command="import_config")

    return parser


def _emit(line: str) -> None:
    """Write one line to stdout without using `print`."""
    sys.stdout.write(f"{line}\n")


def _system_exit_code(value: object) -> int:
    """Normalize `SystemExit.code` to an integer exit status."""
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return 1
    return 1


def _run_init(repo_root: Path) -> int:
    _emit(init(repo_root))
    return 0


def _run_governor_run(args: argparse.Namespace, repo_root: Path) -> int:
    summary, diagnostics_line = run_command(
        repo_root,
        args.targets,
        profile=args.profile,
        baseline=args.baseline,
    )
    _emit(f"run_id: {summary['run_id']}")
    _emit(diagnostics_line)
    _emit(f"decision: {summary['decision']}")
    return 0 if summary["decision"] == "pass" else 1


def _run_checkpoint(args: argparse.Namespace, repo_root: Path) -> int:
    _emit(checkpoint(repo_root, args.label, args.run_id))
    return 0


def _run_compare(args: argparse.Namespace, repo_root: Path) -> int:
    _emit(compare(repo_root, args.x, args.y))
    return 0


def _run_stats(args: argparse.Namespace, repo_root: Path) -> int:
    _emit(
        stats(
            repo_root,
            args.ref,
            color=color_enabled(sys.stdout),
            delete_ref=args.delete_ref,
        )
    )
    return 0


def _run_config(repo_root: Path) -> int:
    _emit(show_config(repo_root, color=color_enabled(sys.stdout)))
    return 0


def _run_export_config(args: argparse.Namespace, repo_root: Path) -> int:
    _emit(export_config(repo_root, args.output))
    return 0


def _run_import_config(args: argparse.Namespace, repo_root: Path) -> int:
    _emit(import_config(repo_root, args.path))
    return 0


def _dispatch(args: argparse.Namespace, repo_root: Path, parser: argparse.ArgumentParser) -> int:
    if args.command == "init":
        return _run_init(repo_root)
    if args.command == "run":
        return _run_governor_run(args, repo_root)
    if args.command == "checkpoint":
        return _run_checkpoint(args, repo_root)
    if args.command == "compare":
        return _run_compare(args, repo_root)
    if args.command == "stats":
        if args.view and args.view != "detail":
            parser.error("stats view must be 'detail' when provided")
        return _run_stats(args, repo_root)
    if args.command == "config":
        return _run_config(repo_root)
    if args.command == "export_config":
        return _run_export_config(args, repo_root)
    if args.command == "import_config":
        return _run_import_config(args, repo_root)
    parser.error(f"Unknown command: {args.command}")
    return 2


def main(argv: list[str] | None = None) -> int:
    """Run Governor v2 from the command line."""
    normalized_argv = _normalize_help_aliases(argv if argv is not None else sys.argv[1:])
    parser = _build_parser()
    try:
        args = parser.parse_args(normalized_argv)
    except SystemExit as exc:
        # argparse uses SystemExit for help and parse failures; keep stable integer returns.
        return _system_exit_code(exc.code)
    repo_root = Path(".").resolve()

    try:
        return _dispatch(args, repo_root, parser)
    except (V2Error, ConfigValidationError, RuntimeError, OSError, ValueError) as exc:
        sys.stderr.write(f"Governor error: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
