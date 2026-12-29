"""Hent verdier til et verktøy ved å klikke i kartet."""

from __future__ import annotations

from qgis.core import Qgis, QgsGeometry, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ...redraw import changed_segments
from ...session import Session
from ...sosi import Document
from ..common import ALLOWED, REACH, REJECTED
from ..view.layers import DocumentLayers
from ..vertices import VertexFinder


DRAWN = ("sted", "linje", "ny grense")
"""Det som tegnes, og ikke bare pekes på."""


class PickTool(QgsMapTool):
    """Et klikk henter en flate, en kurve eller et sted. Å dra flytter kartet.

    Når et sted eller en linje tegnes, settes punktet der venstre knapp trykkes ned. Da flyttes kartet
    med midtre knapp, eller med Shift og venstre knapp.
    """

    picked = pyqtSignal(list, bool)
    """Verdiene, og om feltet er ferdig. En linje er ikke ferdig før høyreklikk eller Enter."""
    message = pyqtSignal(str)
    confirmed = pyqtSignal()
    """Enter i kartet når ingenting skal hentes."""
    left = pyqtSignal()

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas)
        self._session, self._finder, self._layers = session, finder, layers
        self._name, self._kind = "", None
        self._line: list[QgsPointXY] = []
        self._pressed: QPoint | None = None
        self._bands: dict[str, QgsRubberBand] = {}
        """Det som er hentet, etter navnet på feltet."""
        canvas.keyPressed.connect(self._key_pressed)

    def begin(self, name: str, kind: str | None) -> None:
        """Hent en verdi til feltet. Uten ``kind`` kan kartet bare flyttes."""
        self._name, self._kind, self._line, self._pressed = name, kind, [], None
        picking = Qt.CursorShape.CrossCursor if kind else Qt.CursorShape.OpenHandCursor
        self.setCursor(picking)
        self.canvas().setMapTool(self)
        if kind:
            self.forget(name)

    @property
    def redrawing(self) -> bool:
        """Om en ny grense tegnes nå, så endringen skal vises."""
        return self._kind == "ny grense"

    def forget(self, name: str) -> None:
        if name in self._bands:
            self.canvas().scene().removeItem(self._bands.pop(name))

    def clear(self) -> None:
        for name in list(self._bands):
            self.forget(name)
        self._kind, self._line, self._pressed = None, [], None

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self.clear()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        self.deleteLater()

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._kind in DRAWN and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._pick(event.mapPoint())
        else:
            self._pressed = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if self._pressed is not None:
            self.canvas().panAction(event)

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self._end_line()
        elif event.button() == Qt.MouseButton.LeftButton and self._pressed is not None:
            pressed, self._pressed = self._pressed, None
            if event.pixelPoint() != pressed:
                self.canvas().panActionEnd(event.pixelPoint())
            elif self._kind and self._kind not in DRAWN:
                self._pick(event.mapPoint())

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        # Det første av de to klikkene har alt hentet verdien.
        self._pressed = None
        self._end_line()

    def _pick(self, point: QgsPointXY) -> None:
        if self._kind == "flate":
            index = self._layers.surface_at(point)
            if index is None:
                self.message.emit("Klikk på en flate")
                return
            self.mark_surface(self._name, index)
            self._done([self._session.document.groups[index].serial])
        elif self._kind == "kurve":
            curves = self._layers.curves_near(point, REACH * self.canvas().mapUnitsPerPixel())
            if not curves:
                self.message.emit("Klikk på en grense")
                return
            serial = min(curves, key=lambda s: curves[s].closestSegmentWithContext(point)[0])
            self._mark(self._name, curves[serial])
            self._done([serial])
        elif self._kind == "sted":
            point = self._snap(point)
            self._mark(self._name, QgsGeometry.fromPointXY(point))
            self._done(_values([point]))
        elif self._kind == "ny grense":
            self._line.append(point)
            self._sketch()
        else:
            self._line.append(self._snap(point))
            shape = QgsGeometry.fromPolylineXY(self._line) if len(self._line) > 1 else None
            self._mark(self._name, shape or QgsGeometry.fromPointXY(self._line[0]))
            self.picked.emit(_values(self._line), False)

    def _done(self, values: list) -> None:
        self._kind = None
        self.picked.emit(values, True)

    def _sketch(self) -> None:
        """Vis klikkene. Bare endene festes, ellers blir en liten retting trukket til den gamle grensen."""
        reach = REACH * self.canvas().mapUnitsPerPixel()
        line = list(self._line)
        for end in {0, len(line) - 1} if line else ():
            line[end] = self._layers.nearest_boundary(line[end], reach)[0]
        self._mark(self._name, QgsGeometry.fromMultiPointXY(line))
        self.picked.emit(_values(line), False)

    def show_change(self, before: Document, after: Document | None) -> None:
        """Vis linjestykkene som blir nye, og dem som forsvinner. None fjerner dem."""
        old, new = (set(), set()) if after is None else changed_segments(before, after)
        for name, segments, color in ((" gammel", old - new, REJECTED), (" ny", new - old, ALLOWED)):
            self.forget(name)
            if segments:
                lines = [[self._place(ne) for ne in segment] for segment in segments]
                self._mark(name, QgsGeometry.fromMultiPolylineXY(lines), color)

    def _place(self, ne) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)

    def _end_line(self) -> None:
        if self._kind == "ny grense" and self._line:
            self.confirmed.emit()  # linjen beholdes, så brukeren kan tegne videre når den ikke kan brukes
        if self._kind == "linje" and self._line:
            values, self._line = _values(self._line), []
            self._done(values)

    def _key_pressed(self, event) -> None:
        if not self.isActive():
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._kind in ("linje", "ny grense"):
                self._end_line()
            else:
                self.confirmed.emit()
        elif event.key() == Qt.Key.Key_Backspace and self._kind == "ny grense" and self._line:
            self._line.pop()
            self._sketch()
        elif event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def _snap(self, point: QgsPointXY) -> QgsPointXY:
        """Et punkt på en grense like ved, eller stedet det ble klikket."""
        found = self._finder.nearest(point.y(), point.x(), REACH * self.canvas().mapUnitsPerPixel())
        if not found:
            return point
        serial, index = found
        north, east = self._finder.world(self._session.document.by_serial[serial].coordinates[index])
        return QgsPointXY(east, north)

    def mark_surface(self, name: str, index: int) -> None:
        self._mark(name, self._layers.outline(index))

    def _mark(self, name: str, geometry: QgsGeometry, color: QColor = ALLOWED) -> None:
        self.forget(name)
        band = self._bands[name] = QgsRubberBand(self.canvas(), geometry.type())
        band.setStrokeColor(color)
        band.setFillColor(QColor(0, 90, 200, 50))
        band.setWidth(3)
        if geometry.type() == Qgis.GeometryType.Point:
            band.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
            band.setIconSize(12)
        band.setToGeometry(geometry, self._layers.surfaces)


def _values(points: list[QgsPointXY]) -> list[float]:
    """Nord og øst for hvert punkt."""
    return [value for point in points for value in (point.y(), point.x())]
