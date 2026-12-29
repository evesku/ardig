"""Google Street View på et sted i kartet, åpnet i nettleseren.

Adressen er en Google Maps URL, som ikke krever konto eller nøkkel:
https://developers.google.com/maps/documentation/urls/get-started
Å vise bildene inne i ARDig ville krevd begge deler.
"""

from __future__ import annotations

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsPointXY,
    QgsProject,
)
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QEvent, QObject, QPoint, Qt, QUrl, pyqtSignal
from qgis.PyQt.QtGui import QAction, QDesktopServices
from qgis.PyQt.QtWidgets import QApplication

ADDRESS = "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat:.6f},{lon:.6f}"


class StreetView(QObject):
    """Åpner stedet under pekeren, eller det neste stedet det klikkes på.

    Klikket fanges før det når verktøyet som er i bruk, så en linje som tegnes, blir stående.
    """

    message = pyqtSignal(str)

    def __init__(self, canvas: QgsMapCanvas, action: QAction):
        super().__init__(canvas)
        self._canvas, self._action = canvas, action
        self._pressed: QPoint | None = None
        self._armed = False

    def use(self, pointer: QgsPointXY | None) -> None:
        """Åpne ``pointer``. Er pekeren utenfor kartet, ventes det på et klikk, og et nytt trykk avbryter."""
        if self._armed or pointer is not None:
            self.stop()
            if pointer is not None:
                self.open(pointer)
            return
        self._armed = True
        # Bare mens det ventes. Ellers får filteret hendelser fra et kart som er i ferd med å slettes.
        for watched in (self._canvas, self._canvas.viewport()):
            watched.installEventFilter(self)
        self._action.setChecked(True)
        self._canvas.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._canvas.setFocus()
        self.message.emit("Klikk i kartet der du vil se Street View. Esc avbryter")

    def stop(self) -> None:
        if self._armed:
            self._armed, self._pressed = False, None
            for watched in (self._canvas, self._canvas.viewport()):
                watched.removeEventFilter(self)
            self._canvas.viewport().unsetCursor()
            self.message.emit("")
        self._action.setChecked(False)

    def open(self, point: QgsPointXY) -> None:
        source = self._canvas.mapSettings().destinationCrs()
        target = QgsCoordinateReferenceSystem("EPSG:4326")
        try:
            place = QgsCoordinateTransform(source, target, QgsProject.instance()).transform(point)
        except QgsCsException:
            self.message.emit("Fant ikke breddegrad og lengdegrad for stedet")
            return
        if QDesktopServices.openUrl(QUrl(ADDRESS.format(lat=place.y(), lon=place.x()))):
            self.message.emit("Street View åpnes i nettleseren")
        else:
            self.message.emit("Fant ingen nettleser å åpne Street View i")

    def eventFilter(self, watched, event) -> bool:
        if not self._armed:
            return False
        kind = event.type()
        if kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress) and event.key() == Qt.Key.Key_Escape:
            if kind == QEvent.Type.KeyPress:
                self.stop()
            event.accept()
            return True
        if watched is not self._canvas.viewport():
            return False
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            if event.button() == Qt.MouseButton.LeftButton:
                self._pressed = event.pos()
                return True
            return event.button() == Qt.MouseButton.RightButton
        if kind == QEvent.Type.MouseButtonRelease:
            if event.button() == Qt.MouseButton.RightButton:
                self.stop()
                return True
            if event.button() == Qt.MouseButton.LeftButton:
                pressed, self._pressed = self._pressed, None
                moved = pressed is None or (event.pos() - pressed).manhattanLength() >= QApplication.startDragDistance()
                if not moved:
                    point = self._canvas.getCoordinateTransform().toMapCoordinates(event.pos().x(), event.pos().y())
                    self.stop()
                    self.open(point)
                return True
        return False
