"""Hvor langt brukeren er kommet i en fil, til neste gang den åpnes.

Ligger i en liten fil ved siden av SOSI-filen, så den kan bli med til en annen
maskin. Den er ikke en del av dataene. Kan den ikke skrives der, brukes en egen
mappe på maskinen.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path
from typing import Any

from qgis.PyQt.QtCore import QStandardPaths

from ...session import write_file

SUFFIX = ".ardig.json"


def progress_folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "fremdrift"


def _beside(path: Path) -> Path:
    return path.with_name(path.name + SUFFIX)


def _in_folder(path: Path) -> Path:
    return progress_folder() / f"{sha256(str(path.absolute()).encode()).hexdigest()[:24]}.json"


def read_progress(path: Path) -> dict[str, Any]:
    """Det som er skrevet sist. Tomt når det ikke finnes, eller ikke kan leses."""
    found = []
    for file in (_beside(path), _in_folder(path)):
        try:
            data = json.loads(file.read_bytes())
            if isinstance(data, dict):
                found.append((file.stat().st_mtime_ns, data))
        except (OSError, ValueError):
            continue
    return max(found, key=lambda item: item[0], default=(0, {}))[1]


def write_progress(paths: Iterable[Path], data: dict[str, Any]) -> bool:
    """Skriv det samme for flere filer: den som ble åpnet, og den endringene er lagret i.

    False når minst én av dem måtte legges i mappen på maskinen.
    """
    content, beside = json.dumps(data).encode(), True
    for path in paths:
        try:
            write_file(_beside(path), content)
        except OSError:
            file = _in_folder(path)
            file.parent.mkdir(parents=True, exist_ok=True)
            write_file(file, content)
            beside = False
        else:
            # Den gamle kan ellers se nyere ut hvis klokken stilles.
            _in_folder(path).unlink(missing_ok=True)
    return beside
