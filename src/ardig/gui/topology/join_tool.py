"""Knytt sammen løse ender ved å peke på stedet."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from qgis.core import Qgis, QgsGeometry, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ...evaluation import FAILURES
from ...session import Session
from ..common import ALLOWED, reason

HELP = "Klikk der løse ender skal møtes. Ringen viser hvor langt unna de kan være. Esc avslutter"


class JoinTool(QgsMapTool):
    """Et klikk knytter sammen endene innenfor ringen. Å dra flytter kartet."""

    joined = pyqtSignal(object)
    """Resultatet, som en ``ToolRun``."""
    message = pyqtSignal(str)
    left = pyqtSignal()

    def __init__(self, canvas: QgsMapCanvas, session: Session, radius: Callable[[], float]):
        super().__init__(canvas)
        self._session, self._radius = session, radius
        self._pressed: QPoint | None = None
        self._ring = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._ring.setColor(ALLOWED)
        self._ring.setWidth(2)
        self.setCursor(Qt.CursorShape.CrossCursor)
        canvas.keyPressed.connect(self._key_pressed)

    def start(self) -> None:
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(HELP)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if self._pressed is not None:
            self.canvas().panAction(event)
            return
        circle = QgsGeometry.fromPointXY(event.mapPoint()).buffer(self._radius(), 16).asPolygon()
        self._ring.reset(Qgis.GeometryType.Line)
        for point in circle[0] if circle else ():
            self._ring.addPoint(point)

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._pressed is None:
            return
        pressed, self._pressed = self._pressed, None
        if event.pixelPoint() != pressed:
            self.canvas().panActionEnd(event.pixelPoint())
        else:
            self.join(event.mapPoint())

    def join(self, point: QgsPointXY) -> None:
        values = {
            "sted": [Decimal(repr(point.y())), Decimal(repr(point.x()))],
            "avstand": Decimal(str(round(self._radius(), 2))),
        }
        try:
            result = self._session.run("knytt", values)
        except FAILURES as error:
            self.message.emit(f"Ikke knyttet sammen. {reason(error)}")
        else:
            self.joined.emit(result)

    def deactivate(self) -> None:
        self._pressed = None
        self._ring.reset(Qgis.GeometryType.Line)
        super().deactivate()

    def dispose(self) -> None:
        self.canvas().keyPressed.disconnect(self._key_pressed)
        self.canvas().scene().removeItem(self._ring)
        self.deleteLater()

    def _key_pressed(self, event) -> None:
        if self.isActive() and event.key() == Qt.Key.Key_Escape:
            self.left.emit()
