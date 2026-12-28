"""Starter kartvinduet fra en nedlastet mappe, uten at ARDig er installert.

QGIS setter sin egen PYTHONPATH på Windows, så mappen må legges til her.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ardig.gui.__main__ import main  # noqa: E402

raise SystemExit(main())
