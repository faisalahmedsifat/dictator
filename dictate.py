#!/usr/bin/env python3
"""Compatibility & PyInstaller entrypoint — delegates to dictator.cli."""
from __future__ import annotations

import multiprocessing
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    _SRC = str(Path(__file__).resolve().parent / "src")
    if _SRC not in sys.path:
        sys.path.insert(0, _SRC)

from dictator.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
