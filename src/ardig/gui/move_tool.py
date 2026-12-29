"""Dra i et punkt på en grense, eller et punkt med egenskaper, med kontroll mens musen beveger seg."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ..evaluation import FAILURES, ToolRun
from ..session import Session
from ..topology import CURVES, EditRejected
from .layers import DocumentLayers
from .vertices import VertexFinder

REACH = 10  # piksler
ADDING = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
"""Taster som legger flaten til dem som er valgt."""
ALLOWED, REJECTED = QColor(0, 90, 200), QColor(200, 30, 30)


class MoveTool(QgsMapTool):
    """Venstre knapp flytter et punkt når pekeren er over et, og ellers kartet."""

    moved = pyqtSignal(object)
    message = pyqtSignal(str)
    clicked = pyqtSignal(object, bool)
    """Stedet i kartet når det klikkes uten å dra, og om Shift eller Ctrl er nede. None når Esc trykkes."""
    rejected = pyqtSignal(str)
    """Årsaken til at punktet ikke kan slippes der pekeren er nå."""

    def __init__(
        self,
        canvas: QgsMapCanvas,
        session: Session,
        finder: VertexFinder,
        layers: DocumentLayers,
        describe: Callable[[ToolRun], str],
    ):
        super().__init__(canvas)
        self._session, self._finder, self._layers, self._describe = session, finder, layers, describe
        self.locked = False
        """Om bare kartet kan flyttes, fordi filen er skjult."""
        self._grabbed: tuple[int, int] | None = None
        self._panning = False
        self._start: QPoint | None = None
        self._old = (0, 0)
        self._marker = QgsVertexMarker(canvas)
        self._marker.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        self._marker.setIconSize(14)
        self._marker.setPenWidth(3)
        self._marker.setColor(ALLOWED)
        self._marker.hide()
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._band.setWidth(3)
        # Mens en museknapp er nede sender QGIS taster hit, og ikke til verktøyet.
        canvas.keyPressed.connect(self._key_pressed)

    @property
    def dragging(self) -> bool:
        return self._grabbed is not None

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._grabbed = None if self.locked else self._hit(event)
        self._start = event.pixelPoint()
        self._panning = self._grabbed is None
        if self._grabbed:
            serial, index = self._grabbed
            self._old = self._session.document.by_serial[serial].coordinates[index]

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if self._panning:
            self.canvas().panAction(event)
        elif self._grabbed:
            self._try(event)
        else:
            self._hover(event)

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._panning:
            self._panning = False
            if event.pixelPoint() != self._start:
                self.canvas().panActionEnd(event.pixelPoint())
            else:
                self.clicked.emit(event.mapPoint(), bool(event.modifiers() & ADDING))
            return
        if not self._grabbed:
            return
        # Et klikk uten bevegelse skal ikke flytte punktet til pekeren.
        if event.pixelPoint() == self._start:
            self.cancel()
            self.clicked.emit(event.mapPoint(), bool(event.modifiers() & ADDING))
            return
        action, values = self._action, self._values(event)
        self.cancel()
        try:
            result = self._session.run(action, values)
        except FAILURES as error:
            self.message.emit(f"Ikke flyttet. {_reason(error)}")
        else:
            self.moved.emit(result)

    def _key_pressed(self, event) -> None:
        if event.key() != Qt.Key.Key_Escape or not self.isActive():
            return
        if self._grabbed:
            self.cancel()
            self.message.emit("Flyttingen er avbrutt")
        else:
            self.clicked.emit(None, False)

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def cancel(self) -> None:
        self._grabbed = None
        self._panning = False
        self._band.reset(Qgis.GeometryType.Line)
        self._marker.hide()

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        for item in (self._marker, self._band):
            self.canvas().scene().removeItem(item)
        self.deleteLater()

    def _hit(self, event: QgsMapMouseEvent) -> tuple[int, int] | None:
        """Serienummeret og punktnummeret. Et punkt med egenskaper går foran en grense."""
        point, reach = event.mapPoint(), REACH * self.canvas().mapUnitsPerPixel()
        index = self._layers.area_point_near(point, reach)
        if index is not None:
            return self._session.document.groups[index].serial, 0
        return self._finder.nearest(point.y(), point.x(), reach)

    @property
    def _action(self) -> str:
        """Verktøyet som flytter det brukeren drar i."""
        return "flytt-punkt" if self._grabbed_point else "flytt"

    @property
    def _grabbed_point(self) -> bool:
        return self._session.document.by_serial[self._grabbed[0]].name == "PUNKT"

    def _hover(self, event: QgsMapMouseEvent) -> None:
        found = None if self.locked else self._hit(event)
        if not found:
            self._marker.hide()
            self.canvas().setCursor(Qt.CursorShape.OpenHandCursor)
            return
        serial, index = found
        self._show_marker(self._session.document.by_serial[serial].coordinates[index], ALLOWED)
        self.canvas().setCursor(Qt.CursorShape.CrossCursor)

    def _try(self, event: QgsMapMouseEvent) -> None:
        try:
            result = self._session.preview(self._action, self._values(event))
        except FAILURES as error:
            color = REJECTED
            self.message.emit(f"Ikke lov her. {_reason(error)}")
            self.rejected.emit(_reason(error))
        else:
            color = ALLOWED
            self.message.emit(self._describe(result))
        self._draw(event.mapPoint(), color)

    def _values(self, event: QgsMapMouseEvent) -> dict:
        serial, index = self._grabbed
        point = event.mapPoint()
        what = {"punkt": serial} if self._grabbed_point else {"kurve": serial, "punkt": index + 1}
        return {**what, "til": [Decimal(repr(point.y())), Decimal(repr(point.x()))]}

    def _draw(self, to: QgsPointXY, color: QColor) -> None:
        """Vis hvor linjene vil gå på alle kurvene som følger med."""
        document = self._session.document
        self._band.reset(Qgis.GeometryType.Line)
        self._band.setStrokeColor(color)
        self._band.setLineStyle(
            Qt.PenStyle.SolidLine if color is ALLOWED else Qt.PenStyle.DashLine
        )
        part = 0
        for number in () if self._grabbed_point else document.groups_at(self._old):
            curve = document.groups[number]
            if curve.name not in CURVES:
                continue
            points = curve.coordinates
            for a, b in zip(points, points[1:]):
                if self._old in (a, b):
                    for ne in (a, b):
                        point = to if ne == self._old else self._map_point(ne)
                        self._band.addPoint(point, True, part)
                    part += 1
        self._marker.setCenter(to)
        self._marker.setColor(color)
        self._marker.show()

    def _show_marker(self, ne: tuple[int, int], color: QColor) -> None:
        self._marker.setCenter(self._map_point(ne))
        self._marker.setColor(color)
        self._marker.show()

    def _map_point(self, ne: tuple[int, int]) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)


def _reason(error: Exception) -> str:
    return str(error.problems[0]) if isinstance(error, EditRejected) else str(error)
