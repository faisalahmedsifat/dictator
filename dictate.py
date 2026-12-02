#!/usr/bin/env python3
"""Compatibility entrypoint — delegates to dictator.cli."""
from __future__ import annotations

import sys
from pathlib import Path

_SRC = str(Path(__file__).resolve().parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from dictator.cli import main

if __name__ == "__main__":
    main()
