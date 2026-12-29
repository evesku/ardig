"""Slå sammen en flate med en av naboene."""

from __future__ import annotations

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ...merge import neighbours
from ...evaluation import FAILURES
from ...session import Session
from ..common import ALLOWED, reason
from ..view.layers import DocumentLayers

HELP = "Klikk på en naboflate for å slå den sammen med den valgte. Esc avbryter"
FIRST = "Klikk på flaten som skal beholde egenskapene. Esc avbryter"


class MergeTool(QgsMapTool):
    """Pekeren viser hvilken flate som blir med, og å dra flytter kartet."""

    merged = pyqtSignal(object)
    """Resultatet når flatene er slått sammen."""
    previewed = pyqtSignal(object)
    """Dokumentet slik det blir med naboen under pekeren, eller None."""
    picked = pyqtSignal(int)
    """Gruppenummeret til flaten det ble klikket på, når ingen er valgt ennå."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å slå sammen."""

    def __init__(self, canvas: QgsMapCanvas, session: Session, layers: DocumentLayers):
        super().__init__(canvas)
        self._session, self._layers = session, layers
        self._surface: int | None = None
        self._neighbours: set[int] = set()
        self._over: int | None = None
        self._start: QPoint | None = None
        self.valid = False
        """Om pekeren er over en flate som kan slås sammen med den valgte."""
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
        self._band.setStrokeColor(ALLOWED)
        self._band.setFillColor(QColor(0, 90, 200, 70))
        self._band.setWidth(2)
        canvas.keyPressed.connect(self._key_pressed)

    def begin(self, index: int | None, pointer: QgsPointXY | None = None) -> None:
        """Gjør klar til å utvide flaten med dette gruppenummeret. Uten et nummer er den første som klikkes flaten."""
        self.cancel()
        self._surface, self._neighbours = None, set()
        if index is not None:
            surface = self._session.document.groups[index]
            self._surface = surface.serial
            self._neighbours = neighbours(self._session.document, surface)
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(self._help)
        if pointer is not None:
            self._point_at(pointer)

    @property
    def _help(self) -> str:
        return FIRST if self._surface is None else HELP

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.canvas().panAction(event)
        else:
            self._point_at(event.mapPoint())

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        start, self._start = self._start, None
        if event.pixelPoint() != start:
            self.canvas().panActionEnd(event.pixelPoint())
            return
        if self._surface is None:
            index = self._layers.surface_at(event.mapPoint())
            if index is not None:
                self.picked.emit(index)
            return
        self._point_at(event.mapPoint())
        if self._over is None:
            self.message.emit("Klikk på en flate som har felles grense med den valgte")
            return
        try:
            result = self._session.run("slå-sammen", self._values(self._over))
        except FAILURES as error:
            self.message.emit(f"Ikke slått sammen. {reason(error)}")
            return
        self.cancel()
        self.merged.emit(result)

    def cancel(self) -> None:
        self._start = None
        self._clear()

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        self.canvas().scene().removeItem(self._band)
        self.deleteLater()

    def _key_pressed(self, event) -> None:
        if self.isActive() and event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def _point_at(self, point: QgsPointXY) -> None:
        index = self._layers.surface_at(point)
        if index not in self._neighbours:
            index = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if index is None else Qt.CursorShape.PointingHandCursor)
        if index == self._over:
            return
        self._clear()
        if index is None:
            self.previewed.emit(None)
            self.message.emit(self._help)
            return
        self._over = index
        self._band.setToGeometry(self._layers.outline(index), self._layers.surfaces)
        try:
            result = self._session.sketch("slå-sammen", self._values(index))
        except FAILURES as error:
            self.previewed.emit(None)
            self.message.emit(str(error))
            return
        self.valid = True
        self.previewed.emit(result.document)

    def _clear(self) -> None:
        self._over, self.valid = None, False
        self._band.reset(Qgis.GeometryType.Polygon)

    def _values(self, index: int) -> dict:
        return {"flate": self._surface, "med": self._session.document.groups[index].serial}
