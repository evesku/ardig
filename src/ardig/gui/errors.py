"""Uventede feil: ta vare på endringene, skriv feilen i en logg, og la brukeren jobbe videre.

Uten dette avslutter PyQt hele programmet når en funksjon feiler.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from types import TracebackType

from qgis.PyQt.QtCore import QObject, Qt, QTimer
from qgis.PyQt.QtWidgets import QMainWindow, QMessageBox

from .files.backup import BackupKeeper
from .journal import write


class ErrorCatcher(QObject):
    """Tar imot feilene ingen andre har tatt seg av, fra ``install`` til ``remove``."""

    def __init__(self, window: QMainWindow, backup: BackupKeeper):
        super().__init__(window)
        self._window, self._backup = window, backup
        self._seen: set[str] = set()
        """Stedene i koden som har feilet. En feil når pekeren flyttes, kommer mange ganger i sekundet."""
        self._handling = False
        self.box: QMessageBox | None = None
        """Meldingen som vises nå."""

    def install(self) -> None:
        sys.excepthook = self.catch

    def remove(self) -> None:
        sys.excepthook = sys.__excepthook__

    def catch(self, kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        if not issubclass(kind, Exception) or self._handling:
            sys.__excepthook__(kind, error, trace)
            return
        self._handling = True
        try:
            self._catch(kind, error, trace)
        except Exception:
            # En feil her ville ellers avsluttet programmet likevel.
            traceback.print_exc()
        finally:
            self._handling = False

    def _catch(self, kind: type[Exception], error: Exception, trace: TracebackType | None) -> None:
        frames = traceback.extract_tb(trace)
        place = f"{kind.__name__} {[(frame.filename, frame.lineno) for frame in frames]}"
        if place in self._seen:
            write(f"Den samme feilen igjen: {error!r}")
            self._backup.again()  # Feilen kan ha stanset det som ellers sier fra om endringen.
            self._window.statusBar().showMessage("Den samme feilen kom igjen. Den står i loggen")
            return
        self._seen.add(place)
        text = "".join(traceback.format_exception(kind, error, trace))
        log = write(f"UVENTET FEIL\n{text}")
        if not log:
            sys.__excepthook__(kind, error, trace)
        rescued = self._backup.write()
        # Feilen kan ha kommet mens Qt tegner, og da kan ikke et vindu åpnes.
        QTimer.singleShot(0, lambda: self._show(text, log, rescued))

    def _show(self, text: str, log: Path | None, rescued: bool) -> None:
        if self.box or not self._window.isVisible():
            return
        about = ["Ser noe feil ut i kartet, lagrer du og åpner den nye filen."]
        if rescued:
            about.insert(0, "Endringene dine er sikkerhetskopiert.")
        about.append(f"Feilen står i {log}." if log else "Feilen kunne ikke skrives i loggen.")
        box = self.box = QMessageBox(self._window)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Noe gikk galt")
        box.setText("Det siste du gjorde, ble kanskje ikke fullført. Du kan jobbe videre.")
        box.setInformativeText("\n\n".join(about))
        box.setDetailedText(text)
        box.finished.connect(self._closed)
        box.open()

    def _closed(self, _result: int) -> None:
        self.box = None
