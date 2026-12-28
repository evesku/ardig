"""Tegn en linje over en flate for å dele den, med arealene mens linjen tegnes."""

from __future__ import annotations

from decimal import Decimal
from math import sqrt

from qgis.core import Qgis, QgsGeometry, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ..session import Session
from ..sosi import SosiError
from ..topology import EditRejected
from .move_tool import ALLOWED, REACH, _reason
from .vertices import VertexFinder

HELP = "Klikk ut linjen fra grense til grense. Høyreklikk eller Enter deler, Esc avbryter"


class SplitTool(QgsMapTool):
    """Klikk legger til punkt, og å dra flytter kartet."""

    split = pyqtSignal(object)
    """Resultatet når flaten er delt."""
    previewed = pyqtSignal(object)
    """Delene slik linjen er nå, eller None når den ikke deler flaten."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å dele."""

    def __init__(self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder):
        super().__init__(canvas)
        self._session, self._finder = session, finder
        self._surface = 0
        self._outline = QgsGeometry()
        self._points: list[QgsPointXY] = []
        self._start: QPoint | None = None
        self.valid = False
        """Om linjen deler flaten slik den er nå."""
        self._marker = QgsVertexMarker(canvas)
        self._marker.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        self._marker.setIconSize(14)
        self._marker.setPenWidth(3)
        self._marker.setColor(ALLOWED)
        self._marker.hide()
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._band.setStrokeColor(ALLOWED)
        self._band.setWidth(3)
        self.setCursor(Qt.CursorShape.CrossCursor)
        canvas.keyPressed.connect(self._key_pressed)

    @property
    def drawing(self) -> bool:
        return bool(self._points)

    def begin(self, surface: int, outline: QgsGeometry) -> None:
        """Gjør klar til å dele flaten med dette serienummeret."""
        self.cancel()
        self._surface, self._outline = surface, outline
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(HELP)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.canvas().panAction(event)
            return
        point, on_boundary = self._snap(event.mapPoint())
        self._marker.setCenter(point)
        self._marker.setVisible(on_boundary)
        if self._points:
            self._preview([*self._points, point])

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.finish()
        elif event.button() == Qt.MouseButton.LeftButton and self._start is not None:
            start, self._start = self._start, None
            if event.pixelPoint() != start:
                self.canvas().panActionEnd(event.pixelPoint())
                return
            self._points.append(self._snap(event.mapPoint())[0])
            self._preview(self._points)

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        # Det første av de to klikkene har alt lagt til punktet.
        self._start = None
        if event.button() == Qt.MouseButton.LeftButton:
            self.finish()

    def finish(self) -> None:
        """Del flaten langs linjen, hvis den går helt over."""
        if not self._points:
            return
        try:
            result = self._session.run("del", self._values(self._points))
        except (EditRejected, SosiError) as error:
            self._preview(self._points)
            self.message.emit(f"Ikke delt. {_reason(error)}")
            return
        self.cancel()
        self.split.emit(result)

    def remove_last(self) -> None:
        if self._points:
            self._points.pop()
            self._preview(self._points)

    def cancel(self) -> None:
        self._points, self._start, self.valid = [], None, False
        self._band.reset(Qgis.GeometryType.Line)
        self._marker.hide()

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def dispose(self) -> None:
        """Fjern det verktøyet har tegnet i kartet."""
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        for item in (self._marker, self._band):
            self.canvas().scene().removeItem(item)

    def _key_pressed(self, event) -> None:
        if not self.isActive():
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish()
        elif event.key() == Qt.Key.Key_Backspace:
            self.remove_last()
        elif event.key() == Qt.Key.Key_Escape:
            if self._points:
                self.cancel()
                self.previewed.emit(None)
                self.message.emit(HELP)
            else:
                self.left.emit()

    def _snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Nærmeste punkt på en grense, ellers nærmeste sted på flatens egen grense."""
        reach = REACH * self.canvas().mapUnitsPerPixel()
        if found := self._finder.nearest(point.y(), point.x(), reach):
            serial, index = found
            north, east = self._finder.world(self._session.document.by_serial[serial].coordinates[index])
            return QgsPointXY(east, north), True
        distance, nearest, *_ = self._outline.closestSegmentWithContext(point)
        if 0 <= distance and sqrt(distance) < reach:
            return QgsPointXY(nearest), True
        return point, False

    def _preview(self, points: list[QgsPointXY]) -> None:
        """Vis linjen, og hel strek når den deler flaten."""
        try:
            result = self._session.sketch("del", self._values(points))
        except SosiError as error:
            result = None
            if len(points) > 1:
                self.message.emit(str(error))
        self.valid = result is not None
        self._band.reset(Qgis.GeometryType.Line)
        self._band.setLineStyle(Qt.PenStyle.SolidLine if self.valid else Qt.PenStyle.DashLine)
        for point in points:
            self._band.addPoint(point)
        self.previewed.emit(result)

    def _values(self, points: list[QgsPointXY]) -> dict:
        line = [Decimal(repr(value)) for point in points for value in (point.y(), point.x())]
        return {"flate": self._surface, "linje": line}
