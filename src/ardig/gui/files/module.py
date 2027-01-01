"""Filen brukeren jobber i: åpne, lagre, lukke, sikkerhetskopi og fremdrift."""

from __future__ import annotations

import traceback
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox

from ...extensions import Registry
from ...rules import Specification, dataset
from ...session import Session, same_file
from ...sosi import Document, SosiError
from ...topology import is_area_point
from ..journal import write
from ..module import Module
from ..vertices import VertexFinder
from ..view.layers import DocumentLayers
from ..workspace import Workspace
from .backup import Backup, BackupKeeper, abandoned
from .file_label import FileLabel
from .progress import read_progress, write_progress

FILTER = "SOSI (*.sos *.SOS);;Alle filer (*)"


class Opener(Protocol):
    """Det som må gjøres i alle modulene når filen byttes."""

    def open(self, path: Path, content: bytes | None = None) -> bool: ...

    def close_file(self) -> bool: ...

    def progress(self) -> dict[str, Any]:
        """Det modulene skal huske til neste gang filen åpnes."""


class Files(Module):
    name = "Filer"
    icon = "open"

    def __init__(self, workspace: Workspace, registry: Registry, opener: Opener, parent: QObject):
        super().__init__(workspace, parent)
        self._registry, self._opener = registry, opener
        self.backup = BackupKeeper(self)
        self.backup.failed.connect(workspace.message)
        self._warned_progress = False
        self._saved_to: list[Path] = []
        """Filene fremdriften gjelder: den som ble åpnet, og dem den er lagret som."""
        self.open_action = self.function("Åpne", self.choose_file, icon="open", key="apne", default="Ctrl+O")
        self._target: Path | None = None
        """Filen «Lagre» skriver til uten å spørre: den brukeren sist lagret som."""
        self._written: tuple[int, int] | None = None
        """Tiden og størrelsen den fikk da, så det synes om et annet program har endret den."""
        self._made: dict[Path, tuple[int, int] | None] = {}
        """Filene ARDig har lagret siden start, med tiden og størrelsen de fikk da."""
        self.save_action = self.function(
            "Lagre",
            self.save,
            "Lagre endringene. Den første gangen velger du navnet på den nye filen",
            icon="save",
            key="lagre",
            default="Ctrl+S",
            repeats=False,
        )
        self.save_as_action = self.function(
            "Lagre som", self.save_as, "Lagre som enda en ny fil", key="lagre_som", default="Ctrl+Shift+S", repeats=False
        )
        self.close_action = self.function(
            "Lukk fil",
            opener.close_file,
            "Lukk filen uten å avslutte ARDig",
            icon="close",
            key="lukk_fil",
            default="Ctrl+W",
            repeats=False,
        )
        self.label = FileLabel(self.close_action)
        self.label.setObjectName("file")

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.backup.remove()
        self._saved_to, self._warned_progress = [self.session.path], False
        self._target = self._written = None

    def cleared(self) -> None:
        self._saved_to = []
        self._target = self._written = None

    def refresh(self, hidden: bool) -> None:
        session = self.session
        self.save_action.setEnabled(session is not None)
        self.save_as_action.setEnabled(session is not None)
        self.close_action.setEnabled(session is not None)
        self.label.setText(session.path.name + (" · endret" if session.modified else "") if session else "")
        self.backup.follow(session)

    # Åpne og lagre

    @property
    def path(self) -> Path:
        """Filen på disken med det brukeren sist lagret, eller den som ble åpnet."""
        return self._target or self.session.path

    def is_current(self, path: Path) -> bool:
        return same_file(path, self.path)

    def resume(self) -> None:
        """La «Lagre» skrive rett til filen som er åpnet, når ARDig har laget den og ingen har endret den siden."""
        path = self.session.path
        stamp = self._made.get(path.absolute())
        if stamp and stamp == _stamp(path):
            self._target, self._written = path, stamp
            self.session.may_overwrite = True

    def read(self, path: Path, content: bytes | None = None) -> tuple[Session, DocumentLayers, VertexFinder] | None:
        """Les filen. ``content`` er innholdet fra en sikkerhetskopi. None når den ikke kan åpnes."""
        try:
            session = Session(path, self._registry, content=content)
            session.document.check()
            session.specification = specification_for(session.document, self._registry)
            return session, DocumentLayers(session.document, session.specification), VertexFinder(session.document)
        except (SosiError, OSError) as error:
            self.error("Filen kunne ikke åpnes", str(error))
        except Exception as error:
            # En skadet fil kan feile på måter ingen har tenkt på. Da skal den forrige bli stående.
            write(f"Kunne ikke åpne {path.name}\n{traceback.format_exc()}")
            self.error("Filen kunne ikke åpnes", f"ARDig forstår ikke innholdet i filen. Feilen står i loggen.\n\n{error}")
        return None

    def choose_file(self) -> None:
        self.workspace.leaving.emit()
        if not self.may_discard():
            return
        name, _ = QFileDialog.getOpenFileName(self.parent(), "Åpne SOSI-fil", "", FILTER)
        if name:
            self._opener.open(Path(name))

    def save(self) -> bool:
        """Lagre i den samme filen som sist. Den første gangen velger brukeren hvor."""
        if not self.session:
            return False
        if not self._target:
            return self.save_as()
        if self._target.exists() and _stamp(self._target) != self._written:
            self.error(
                "Filen er endret av et annet program",
                f"{self._target.name} er endret etter at du lagret den sist. Velg hvor du vil lagre, så den ikke blir overskrevet.",
            )
            return self.save_as()
        self.workspace.leaving.emit()
        return self.save_to(self._target)

    def save_as(self) -> bool:
        if not self.session:
            return False
        self.workspace.leaving.emit()
        old = self.session.path
        suggestion = self._target or old.with_name(f"{old.stem}_redigert{old.suffix}")
        name, _ = QFileDialog.getSaveFileName(self.parent(), "Lagre som ny fil", str(suggestion), FILTER)
        return bool(name) and self.save_to(Path(name))

    def save_to(self, path: Path) -> bool:
        try:
            self.session.save_as(path)
        except (SosiError, OSError) as error:
            self.error("Filen ble ikke lagret", str(error))
            return False
        self._target, self._written = path, _stamp(path)
        self._made[path.absolute()] = self._written
        self.workspace.actions_outdated.emit()
        self.workspace.message.emit(f"Lagret {path}")
        if path not in self._saved_to:
            self._saved_to.append(path)
        self.save_progress()
        return True

    def may_discard(self) -> bool:
        """Spør om endringer skal lagres. False betyr at brukeren avbrøt."""
        if not self.session or not self.session.modified:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self.parent(),
            "Endringer er ikke lagret",
            f"Vil du lagre endringene i {self._target.name}?" if self._target else "Vil du lagre endringene som en ny fil?",
            buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save,
        )
        names = {buttons.Save: "lagre", buttons.Discard: "ikke lagre"}
        write(f"Spurte om endringene skal lagres. Svaret var {names.get(answer, 'avbryt')}")
        if answer == buttons.Save:
            return self.save()
        return answer == buttons.Discard

    # Sikkerhetskopien

    def offer_backups(self) -> bool:
        """Spør om endringer fra en ARDig som ikke ble avsluttet riktig. True når en kopi er åpnet."""
        opened = False
        for backup in abandoned():
            if opened or not (opened := self._offer_backup(backup)):
                backup.release()
        return opened

    def _offer_backup(self, backup: Backup) -> bool:
        box = QMessageBox(self.parent())
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Endringer som ikke ble lagret")
        box.setText(f"ARDig ble ikke avsluttet riktig sist. Vil du hente fram endringene i {backup.file.name}?")
        box.setInformativeText(f"Kopien er fra {backup.time:%d.%m.%Y kl. %H:%M}. Filen var {backup.file}.")
        restore = box.addButton("Hent fram", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Slett kopien", QMessageBox.ButtonRole.DestructiveRole)
        later = box.addButton("Spør igjen senere", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(restore)
        box.setEscapeButton(later)
        box.exec()
        try:
            if box.clickedButton() is discard:
                backup.remove()
            if box.clickedButton() is not restore or not self._opener.open(backup.file, backup.document.read_bytes()):
                return False
            # Den gamle kopien fjernes først når den nye er skrevet.
            if self.backup.write():
                backup.remove()
            else:
                backup.release()
        except OSError as error:
            self.error("Sikkerhetskopien kunne ikke brukes", str(error))
            return False
        self.workspace.message.emit("Endringene er hentet fram. Lagre dem som en ny fil")
        return True

    # Fremdriften

    def progress(self) -> dict[str, Any]:
        """Det som ble husket sist filen var åpen."""
        return read_progress(self.session.path)

    def save_progress(self) -> None:
        data = self._opener.progress()
        if not data:
            return
        try:
            if not write_progress(self._saved_to, data) and not self._warned_progress:
                self._warned_progress = True
                self.workspace.message.emit(
                    "ARDig kan ikke skrive ved siden av SOSI-filen, så fremdriften huskes bare på denne maskinen"
                )
        except OSError as error:
            self.workspace.message.emit(f"Fremdriften ble ikke lagret: {error}")


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        about = path.stat()
    except OSError:
        return None
    return about.st_mtime_ns, about.st_size


def specification_for(document: Document, registry: Registry) -> Specification | None:
    """Den første kjente spesifikasjonen som har regler for flatene i filen, og gjelder datasettet."""
    product = dataset(document)
    for name in registry.specifications:
        specification = registry.load_specification(name)
        if product not in specification.not_for and any(
            (group.name == "FLATE" or is_area_point(group)) and specification.covers(group)
            for group in document.groups
        ):
            return specification
    return None
