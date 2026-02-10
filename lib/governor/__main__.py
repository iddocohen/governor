"""Module entrypoint for running Governor as a script."""

from __future__ import annotations

from governor.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
