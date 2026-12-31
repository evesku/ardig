"""Fjern ett punkt på en grense med et klikk."""

from __future__ import annotations

from itertools import pairwise

from qgis.core import Qgis, QgsGeometry, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ...evaluation import FAILURES, ToolRun
from ...session import Session
from ...sosi import Document
from ...topology import CURVES, is_loose_end
from ..common import ALLOWED, REACH, REJECTED, reason
from ..vertices import VertexFinder
from ..view.layers import DocumentLayers

HELP = "Klikk på punktet som skal fjernes. Ctrl+Z angrer. Esc avslutter"


class RemovePointTool(QgsMapTool):
    """Punktet under pekeren er rødt, og linjen uten det vises. Å dra flytter kartet."""

    finished = pyqtSignal(object)
    """Resultatet når et punkt er fjernet."""
    previewed = pyqtSignal(object)
    """Resultatet slik det blir uten punktet under pekeren, eller None."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å fjerne punkt."""

    def __init__(self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers):
        super().__init__(canvas)
        self._session, self._finder, self._layers = session, finder, layers
        self._over: tuple[int, int] | None = None
        """Serienummeret til kurven og punktnummeret fra 0 under pekeren."""
        self._start: QPoint | None = None
        self._marker = QgsVertexMarker(canvas)
        self._marker.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        self._marker.setIconSize(14)
        self._marker.setPenWidth(3)
        self._marker.setColor(REJECTED)
        self._marker.hide()
        self._gone = self._band(REJECTED, Qt.PenStyle.DashLine)
        self._new = self._band(ALLOWED, Qt.PenStyle.SolidLine)
        canvas.keyPressed.connect(self._key_pressed)

    def _band(self, color, style) -> QgsRubberBand:
        band = QgsRubberBand(self.canvas(), Qgis.GeometryType.Line)
        band.setStrokeColor(color)
        band.setLineStyle(style)
        band.setWidth(3)
        return band

    def start(self) -> None:
        self.cancel()
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(HELP)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pixelPoint()

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        self.canvasPressEvent(event)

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
        point = event.mapPoint()
        found = self._hit(point)
        if found is None:
            self.message.emit(HELP)
            return
        try:
            result = self._session.run("fjern-punkt", self._values(found))
        except FAILURES as error:
            self.message.emit(f"Ikke fjernet. {reason(error)}")
            return
        self.cancel()
        self.finished.emit(result)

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
        for item in (self._marker, self._gone, self._new):
            self.canvas().scene().removeItem(item)
        self.deleteLater()

    def _key_pressed(self, event) -> None:
        if self.isActive() and event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def _hit(self, point: QgsPointXY) -> tuple[int, int] | None:
        found = self._finder.nearest(point.y(), point.x(), REACH * self.canvas().mapUnitsPerPixel())
        if found is None:
            return None
        # Ligger flere løse ender oppå hverandre, gjelder det den grensen pekeren er nærmest.
        document = self._session.document
        ne = document.by_serial[found[0]].coordinates[found[1]]
        ends = [
            (document.groups[number].serial, index)
            for number in document.groups_at(ne)
            if document.groups[number].name in CURVES
            for index, other in enumerate(document.groups[number].coordinates)
            if other == ne and is_loose_end(document, number, index)
        ]
        if found not in ends or len(ends) < 2:
            return found
        return min(ends, key=lambda end: self._distance(point, *end))

    def _distance(self, point: QgsPointXY, serial: int, index: int) -> float:
        """Avstanden fra pekeren til linjestykket som ender i punktet."""
        points = self._session.document.by_serial[serial].coordinates
        inner = points[1] if index == 0 else points[-2]
        line = QgsGeometry.fromPolylineXY([self._map_point(points[index]), self._map_point(inner)])
        return line.distance(QgsGeometry.fromPointXY(point))

    def _values(self, found: tuple[int, int]) -> dict:
        return {"kurve": found[0], "punkt": found[1] + 1}

    def _point_at(self, point: QgsPointXY) -> None:
        found = self._hit(point)
        self.setCursor(Qt.CursorShape.OpenHandCursor if found is None else Qt.CursorShape.PointingHandCursor)
        if found == self._over:
            return
        self._clear()
        if found is None:
            self.previewed.emit(None)
            self.message.emit(HELP)
            return
        self._over = found
        document = self._session.document
        self._marker.setCenter(self._map_point(document.by_serial[found[0]].coordinates[found[1]]))
        self._marker.show()
        try:
            result = self._session.preview("fjern-punkt", self._values(found))
        except FAILURES as error:
            self.previewed.emit(None)
            self.message.emit(f"Kan ikke fjernes. {reason(error)}")
            return
        self._draw(document, result)
        self.previewed.emit(result)

    def _draw(self, before: Document, result: ToolRun) -> None:
        """Det som forsvinner stiplet rødt, og det som kommer i stedet med hel strek."""
        after = result.document
        changed = [i for i, (old, new) in enumerate(zip(before.groups, after.groups)) if old is not new]
        for band, one, other in ((self._gone, before, after), (self._new, after, before)):
            part = 0
            for index in changed:
                kept = {frozenset(pair) for pair in pairwise(other.groups[index].coordinates)}
                for a, b in pairwise(one.groups[index].coordinates):
                    if frozenset((a, b)) not in kept:
                        for ne in (a, b):
                            band.addPoint(self._map_point(ne), True, part)
                        part += 1

    def _clear(self) -> None:
        self._over = None
        self._marker.hide()
        for band in (self._gone, self._new):
            band.reset(Qgis.GeometryType.Line)

    def _map_point(self, ne: tuple[int, int]) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)
