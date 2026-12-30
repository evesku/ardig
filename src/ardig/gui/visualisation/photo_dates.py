"""Fotodatoene til flybildene som dekker midten av kartet, som forslag til registreringen.

Listen over prosjekter hos Norge i bilder er åpen, så det trengs ingen innlogging.
Den hentes bare mens noen viser forslagene.
"""

from __future__ import annotations

from qgis.core import QgsPointXY
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QObject, QTimer, pyqtSignal

from .nib import NibLogin
from .projects import Project, ProjectService

WAIT = 400
"""Millisekunder kartet må stå stille før listen hentes."""
LOOKING = "Leter etter flybilder …"
NONE = "Ingen flybilder med dato her"
NO_SYSTEM = "Datoforslag krever EUREF89 UTM"


class PhotoDates(QObject):
    found = pyqtSignal(object, str)
    """Prosjektene med dato, de nyeste først, og hvorfor listen er tom når den er det."""

    def __init__(self, canvas: QgsMapCanvas, login: NibLogin, parent: QObject):
        super().__init__(parent)
        self._canvas = canvas
        self._system = ""
        self._wanted = False
        self._listed_at: QgsPointXY | None = None
        self._service = ProjectService(login, self)
        self._service.listed.connect(self._listed)
        self._service.failed.connect(self._failed)
        self._still = QTimer(self)
        self._still.setSingleShot(True)
        self._still.setInterval(WAIT)
        self._still.timeout.connect(self._update)
        canvas.extentsChanged.connect(self._moved)

    def want(self, on: bool) -> None:
        self._wanted = on
        if on:
            self._update()
        else:
            self._stop()

    def open(self, system: str) -> None:
        """En fil med dette koordinatsystemet er åpnet. Tomt når filen ikke oppgir UTM."""
        self._system = system
        self._listed_at = None
        if self._wanted:
            self._update()

    def close(self) -> None:
        self._stop()
        self._system = ""
        self.found.emit([], "")

    def _stop(self) -> None:
        self._still.stop()
        self._service.cancel()
        self._listed_at = None

    def _moved(self) -> None:
        if self._wanted and self._system:
            self._still.start()

    def _update(self) -> None:
        """Hent listen på nytt når kartet har flyttet seg merkbart."""
        if not self._system:
            self.found.emit([], NO_SYSTEM)
            return
        extent = self._canvas.extent()
        center = extent.center()
        if self._listed_at is not None and self._listed_at.distance(center) <= extent.width() / 4:
            return
        self._listed_at = center
        self.found.emit([], LOOKING)
        self._service.list_projects(center, int(self._system.split(":")[1]))

    def _listed(self, projects: list[Project]) -> None:
        dated = [project for project in projects if project.date]
        self.found.emit(dated, "" if dated else NONE)

    def _failed(self, reason: str) -> None:
        self._listed_at = None  # Da prøves det igjen neste gang kartet flyttes.
        self.found.emit([], reason)
