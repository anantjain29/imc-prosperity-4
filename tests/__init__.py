"""Tests for the backtester, the tuners and the round traders.

Run from the repo root with ``python3 -m unittest`` (or ``python3 -m pytest``).
Importing this package puts tools/ on sys.path, so tests import the tools the
same way the scripts import each other (``import backtester``, ``import tuning``).
"""

import sys
from pathlib import Path

_TOOLS = str(Path(__file__).resolve().parents[1] / "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
