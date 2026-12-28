"""Hvor langt brukeren er kommet i en fil, til neste gang den åpnes.

Ligger i en egen mappe og ikke i SOSI-filen, for det er ikke en del av dataene.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path
from typing import Any

from qgis.PyQt.QtCore import QStandardPaths

from ..session import write_file


def progress_folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "fremdrift"


def _file(path: Path) -> Path:
    return progress_folder() / f"{sha256(str(path.absolute()).encode()).hexdigest()[:24]}.json"


def read_progress(path: Path) -> dict[str, Any]:
    """Tom når filen ikke er åpnet før, eller når det som er lagret ikke kan leses."""
    try:
        data = json.loads(_file(path).read_bytes())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_progress(paths: Iterable[Path], data: dict[str, Any]) -> None:
    """Skriv det samme for flere filer: den som ble åpnet, og den endringene er lagret i."""
    for path in paths:
        file = _file(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        write_file(file, json.dumps({"fil": str(path.absolute()), **data}).encode())
