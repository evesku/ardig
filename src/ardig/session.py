"""En åpen fil med angring og lagring, uten brukergrensesnitt."""

from __future__ import annotations

import os
import stat
from collections.abc import Callable, Mapping
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any
from uuid import uuid4

from .evaluation import ToolRun, run_tool, sketch_tool
from .extensions import Registry, ToolResult
from .rules import Specification
from .sosi import Document, SosiError
from .topology import check

UNDO_STEPS = 100


class Session:
    def __init__(
        self,
        path: str | Path,
        registry: Registry,
        specification: Specification | None = None,
        content: bytes | None = None,
    ):
        """Åpne filen. Med ``content`` er innholdet endringer som ikke er lagret, fra en sikkerhetskopi."""
        self.path = Path(path)
        self.registry = registry
        self.specification = specification
        self.photo_date: date | None = None
        """Datoen til flybildet. Settes på objektene som endres, når den ikke er None."""
        self.may_overwrite = False
        """Om ``path`` kan skrives over, fordi ARDig har laget filen selv."""
        self.registration: dict[str, str] = {}
        """Faste verdier for egenskapene under ``registrering``, for eksempel OPPHAV."""
        self.finish_run: Callable[[Document, Document], Document] | None = None
        """Gjør mer i samme steg som neste verktøy, for eksempel merker usikre strekk."""
        self.document = Document.read(self.path) if content is None else Document.from_bytes(content)
        # Kontrollen huskes i dokumentet, så senere endringer går raskt.
        self.problems = check(self.document)
        self._saved = self.document if content is None else None
        self._undo: list[Document] = []
        self._redo: list[Document] = []

    def preview(self, tool: str, values: Mapping[str, Any]) -> ToolRun:
        """Prøv et verktøy uten å endre noe. Gir EditRejected når det ikke er lov."""
        return run_tool(self.registry, tool, self.document, values, self.specification)

    def sketch(self, tool: str, values: Mapping[str, Any]) -> ToolResult:
        """Som ``preview``, men uten kontroll. Til visning mens noe tegnes."""
        return sketch_tool(self.registry, tool, self.document, values, self.specification)

    def run(self, tool: str, values: Mapping[str, Any], *more: Mapping[str, Any]) -> ToolRun:
        """Kjør et verktøy. Med ``more`` kjøres det flere ganger, som angres i ett steg."""
        result = run_tool(
            self.registry,
            tool,
            self.document,
            values,
            self.specification,
            self.photo_date,
            self.registration,
            more,
            self.finish_run,
        )
        if result.document is self.document:
            return result  # verktøyet ga bare meldinger, så det er ingenting å angre
        self._undo = [*self._undo, self.document][-UNDO_STEPS:]
        self._redo = []
        self.document = result.document
        return result

    @property
    def previous(self) -> Document:
        """Dokumentet før den siste endringen."""
        return self._undo[-1]

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def modified(self) -> bool:
        return self.document is not self._saved

    def undo(self) -> None:
        self._redo.append(self.document)
        self.document = self._undo.pop()

    def redo(self) -> None:
        self._undo.append(self.document)
        self.document = self._redo.pop()

    def save_as(self, path: str | Path) -> None:
        """Skriv dokumentet til en annen fil enn den som ble åpnet, hvis ikke ``may_overwrite`` er satt.

        Filen skrives ferdig ved siden av før den tar over navnet, så en feil
        underveis ikke ødelegger en fil som finnes fra før.
        """
        path = Path(path)
        if not self.may_overwrite and same_file(path, self.path):
            raise SosiError("Originalfilen blir ikke overskrevet. Velg et annet navn")
        write_file(path, self.document.to_bytes(), sync=True)
        self._saved = self.document


def same_file(one: Path, other: Path) -> bool:
    return one.absolute() == other.absolute() or one.exists() and other.exists() and one.samefile(other)


def write_file(path: Path, data: bytes, private: bool = False, sync: bool = False) -> None:
    """Skriv hele filen, eller ingenting.

    En fil som finnes, beholder rettighetene og gruppen sin, og en ny får de vanlige.
    Med ``private`` kan bare brukeren lese den. Med ``sync`` er innholdet på disken før
    det tar over navnet, så et strømbrudd ikke ødelegger filen. Det kan ta litt tid.
    """
    temporary = path.with_name(f".{path.name}.{uuid4().hex[:8]}")
    # Lukket for andre til rettighetene er satt, for den gamle filen kan være det.
    closed = private or path.exists()
    try:
        with open(temporary, "xb", opener=partial(os.open, mode=0o600) if closed else None) as file:
            if not private and os.name == "posix":
                _copy_access(path, file.fileno())
            file.write(data)
            if sync:
                file.flush()
                os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _copy_access(path: Path, file: int) -> None:
    """Gi den åpne filen gruppen og rettighetene til den som finnes fra før."""
    try:
        about = path.stat()
    except FileNotFoundError:
        return
    mode = stat.S_IMODE(about.st_mode)
    try:
        os.fchown(file, -1, about.st_gid)
    except OSError:
        # Brukeren er ikke med i gruppen, og da skal ikke en annen gruppe få tilgangen.
        if os.fstat(file).st_gid != about.st_gid:
            mode &= ~stat.S_IRWXG
    try:
        os.fchmod(file, mode)
    except OSError:
        pass  # Noen nettverksdisker har ikke rettigheter som kan endres.
