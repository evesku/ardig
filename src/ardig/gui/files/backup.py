"""Sikkerhetskopi av endringer som ikke er lagret, i tilfelle programmet krasjer.

Hver kopi er tre filer med samme navn: dokumentet, en beskrivelse, og en lås som
viser at ARDig fortsatt er i gang med den. En kopi uten lås er etterlatt.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from qgis.PyQt.QtCore import QLockFile, QObject, QStandardPaths, QTimer, pyqtSignal

from ...session import Session, write_file
from ...sosi import Document

DELAY = 3000
"""Millisekunder fra en endring til den er i kopien."""


def backup_folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "sikkerhetskopier"


class Backup:
    """Én kopi. Låsen holdes til ``release`` eller ``remove``."""

    def __init__(self, folder: Path, name: str):
        self.document = folder / f"{name}.sos"
        self.about = folder / f"{name}.json"
        self._lock = QLockFile(str(folder / f"{name}.lock"))
        # Låsen er bare gammel når prosessen er borte, uansett hvor lenge den har vart.
        self._lock.setStaleLockTime(0)
        self.file = Path()
        """Filen som ble åpnet."""
        self.time = datetime.min

    def acquire(self) -> bool:
        return self._lock.tryLock(0)

    def write(self, file: Path, document: Document) -> None:
        write_file(self.document, document.to_bytes(), private=True)
        about = {"fil": str(file.absolute()), "tid": datetime.now().isoformat(timespec="seconds")}
        write_file(self.about, json.dumps(about).encode(), private=True)

    def read(self) -> bool:
        """Les beskrivelsen. False når kopien ikke er hel."""
        try:
            about = json.loads(self.about.read_bytes())
            self.file, self.time = Path(about["fil"]), datetime.fromisoformat(about["tid"])
        except (OSError, ValueError, KeyError, TypeError):
            return False
        return self.document.is_file()

    def remove(self) -> None:
        for file in (self.about, self.document):
            file.unlink(missing_ok=True)
        self.release()

    def release(self) -> None:
        self._lock.unlock()


def abandoned() -> list[Backup]:
    """Kopiene ingen ARDig er i gang med, nyeste først. De er låst til de slippes."""
    folder, found = backup_folder(), []
    for file in folder.glob("*.json"):
        backup = Backup(folder, file.stem)
        if not backup.acquire():
            continue
        if backup.read():
            found.append(backup)
        else:
            backup.release()
    return sorted(found, key=lambda backup: backup.time, reverse=True)


class BackupKeeper(QObject):
    """Skriver en kopi litt etter hver endring, og fjerner den når alt er lagret."""

    failed = pyqtSignal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._session: Session | None = None
        self._backup: Backup | None = None
        self._written: Document | None = None
        self._warned = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(DELAY)
        self._timer.timeout.connect(self.write)

    def follow(self, session: Session | None) -> None:
        """Kalles etter hver endring, lagring og åpning."""
        self._session = session
        if session is None or not session.modified:
            self.remove()
        elif session.document is not self._written and not self._timer.isActive():
            self._timer.start()

    def again(self) -> None:
        """Se om filen er endret siden sist, når ingen andre har sagt fra."""
        self.follow(self._session)

    def write(self) -> bool:
        self._timer.stop()
        if not self._session or not self._session.modified:
            return False
        document = self._session.document
        try:
            if self._backup is None:
                folder = backup_folder()
                folder.mkdir(parents=True, exist_ok=True)
                backup = Backup(folder, uuid4().hex)
                if not backup.acquire():
                    raise OSError(f"kan ikke skrive i {folder}")
                self._backup = backup
            self._backup.write(self._session.path, document)
        except OSError as error:
            if not self._warned:
                self.failed.emit(f"Sikkerhetskopien ble ikke skrevet: {error}. Lagre ofte")
            self._warned = True
            return False
        self._written, self._warned = document, False
        return True

    def remove(self) -> None:
        """Endringene er lagret eller forkastet."""
        backup = self._stop()
        if backup:
            try:
                backup.remove()
            except OSError as error:
                backup.release()
                self.failed.emit(f"Sikkerhetskopien ble ikke fjernet: {error}")

    def release(self) -> None:
        """Slipp kopien uten å fjerne den."""
        backup = self._stop()
        if backup:
            backup.release()

    def _stop(self) -> Backup | None:
        self._timer.stop()
        backup, self._backup, self._written = self._backup, None, None
        return backup
