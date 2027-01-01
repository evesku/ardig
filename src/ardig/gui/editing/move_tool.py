"""Flytt kartet, eller et punkt på det som er valgt, med kontroll mens musen beveger seg."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from math import hypot

from qgis.core import Qgis, QgsGeometry, QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor

from ...evaluation import FAILURES, ToolRun
from ...session import Session
from ...sosi import Group
from ...topology import CURVES, is_area_point, moving_points
from ..common import ALLOWED, REACH, REJECTED, reason
from ..view.layers import DocumentLayers
from ..vertices import VertexFinder

ON_LINE = 4
"""Avstanden i piksler der et klikk velger grensen, og ikke flaten."""
STILL = 4
"""Så mange piksler kan musen gli før et klikk blir til et drag."""


class MoveTool(QgsMapTool):
    """Et klikk velger, og å dra flytter kartet.

    Med Shift velges et område: dra en boks, eller klikk ut hjørnene i et polygon og slipp Shift.

    Bare et punkt på grensen som er valgt, eller et valgt punkt med egenskaper, kan dras. Ellers er
    det lett å ta tak i en grense når kartet skal flyttes.
    """

    moved = pyqtSignal(object)
    message = pyqtSignal(str)
    clicked = pyqtSignal(object, bool)
    """Stedet i kartet når det klikkes uten å dra, og om Ctrl er nede. None når Esc trykkes."""
    area_chosen = pyqtSignal(object)
    """Boksen eller polygonet som er tegnet, som geometri i kartet."""
    rejected = pyqtSignal(str)
    """Årsaken til at punktet ikke kan slippes der pekeren er nå."""

    def __init__(
        self,
        canvas: QgsMapCanvas,
        session: Session,
        finder: VertexFinder,
        layers: DocumentLayers,
        describe: Callable[[ToolRun], str],
        chosen: Callable[[], list[Group]],
    ):
        super().__init__(canvas)
        self._session, self._finder, self._layers, self._describe = session, finder, layers, describe
        self._chosen = chosen
        self.locked = False
        """Om bare kartet kan flyttes, fordi filen er skjult."""
        self._grabbed: tuple[int, int] | None = None
        self._target_ne: tuple[int, int] | None = None
        """Punktet på en annen grense som det dratte punktet er festet til."""
        self._panning = False
        self._moving = False
        """Om musen har gått langt nok til at det ikke er et klikk."""
        self.dropped: QgsPointXY | None = None
        """Stedet det siste punktet ble sluppet."""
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
        self._corners: list[QgsPointXY] = []
        self._box_start: QPoint | None = None
        """Der venstre knapp ble trykket ned med Shift, til den slippes."""
        self._boxing = False
        self._area = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
        self._area.setStrokeColor(ALLOWED)
        self._area.setFillColor(QColor(0, 90, 200, 35))
        self._area.setWidth(1)
        canvas.keyReleased.connect(self._key_released)
        # Mens en museknapp er nede sender QGIS taster hit, og ikke til verktøyet.
        canvas.keyPressed.connect(self._key_pressed)

    @property
    def dragging(self) -> bool:
        return self._grabbed is not None

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and not self.locked:
            self.cancel()
            self._box_start, self._boxing = event.pixelPoint(), False
            return
        self._close_area()
        self._grabbed = None if self.locked else self._hit(event)
        self._start = event.pixelPoint()
        self._panning, self._moving = self._grabbed is None, False
        if self._grabbed:
            serial, index = self._grabbed
            self._old = self._session.document.by_serial[serial].coordinates[index]

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        # Et raskt klikk for å velge, og så et drag, kommer hit i stedet for til canvasPressEvent.
        self.canvasPressEvent(event)

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if self._box_start is not None:
            self._boxing |= (event.pixelPoint() - self._box_start).manhattanLength() > STILL
            if self._boxing and not self._corners:
                self._draw_area(_box(self.toMapCoordinates(self._box_start), event.mapPoint()))
            return
        if self._corners:
            # Fanger også opp at Shift ble sluppet mens et annet vindu hadde tastaturet.
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._draw_area([*self._corners, event.mapPoint()])
                return
            self._close_area()
        if self._panning or self._grabbed:
            self._moving |= (event.pixelPoint() - self._start).manhattanLength() > STILL
            if not self._moving:
                return
        if self._panning:
            self.canvas().panAction(event)
        elif self._grabbed:
            self._try(event)
        else:
            self._hover(event)

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._box_start is not None:
            self._release_area(event)
            return
        if not self._panning and not self._grabbed:
            return
        # Et klikk skal verken flytte kartet eller punktet.
        if not self._moving:
            self.cancel()
            self.clicked.emit(self.toMapCoordinates(self._start), bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
            self._hover(event)
            return
        if self._panning:
            self._panning = False
            self.canvas().panActionEnd(event.pixelPoint())
            return
        action, values = self._action, self._values(event)
        self.cancel()
        dropped = self._map_point(self._target_ne) if self._target_ne else event.mapPoint()
        try:
            result = self._session.run(action, values)
        except FAILURES as error:
            self.message.emit(f"Ikke flyttet. {reason(error)}")
        else:
            self.dropped = dropped
            self.moved.emit(result)

    def _release_area(self, event: QgsMapMouseEvent) -> None:
        """Avslutt boksen, eller sett et hjørne i polygonet når musen ikke er dratt."""
        start, self._box_start = self._box_start, None
        if self._boxing and not self._corners:
            corners = _box(self.toMapCoordinates(start), event.mapPoint())
            self._drop_area()
            self.area_chosen.emit(QgsGeometry.fromPolygonXY([corners]))
            return
        # Det andre klikket i et dobbeltklikk gir ikke et hjørne til.
        if not self._corners or (self.toCanvasCoordinates(self._corners[-1]) - start).manhattanLength() > STILL:
            self._corners.append(self.toMapCoordinates(start))
        self._draw_area(self._corners)
        self.message.emit("Klikk neste hjørne, og slipp Shift for å velge. Esc avbryter")
        if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._close_area()

    def _close_area(self) -> None:
        """Velg det polygonet dekker, når det har minst tre hjørner."""
        if not self._corners:
            return
        corners = self._corners
        self._drop_area()
        if len(corners) < 3:
            self.message.emit("Et polygon trenger minst tre hjørner. Ctrl+klikk velger ett objekt til")
        else:
            self.area_chosen.emit(QgsGeometry.fromPolygonXY([corners]))

    def _drop_area(self) -> None:
        self._corners, self._box_start, self._boxing = [], None, False
        self._area.reset(Qgis.GeometryType.Polygon)

    def _draw_area(self, corners: list[QgsPointXY]) -> None:
        self._area.reset(Qgis.GeometryType.Polygon)
        for corner in corners:
            self._area.addPoint(corner)

    def _key_released(self, event) -> None:
        # Holdes knappen nede fortsatt, avsluttes det når den slippes.
        if event.key() == Qt.Key.Key_Shift and self.isActive() and self._box_start is None:
            self._close_area()

    def _key_pressed(self, event) -> None:
        if not self.isActive():
            return
        if event.key() == Qt.Key.Key_Backspace and self._corners:
            self._corners.pop()
            self._draw_area(self._corners)
            return
        if event.key() != Qt.Key.Key_Escape:
            return
        if self._corners or self._box_start is not None:
            self._drop_area()
            self.message.emit("Områdevalget er avbrutt")
        elif self._grabbed:
            self.cancel()
            self.message.emit("Flyttingen er avbrutt")
        else:
            self._marker.hide()
            self.clicked.emit(None, False)

    def deactivate(self) -> None:
        self._drop_area()
        self.cancel()
        super().deactivate()

    def cancel(self) -> None:
        self._grabbed = None
        self._panning = False
        self._band.reset(Qgis.GeometryType.Line)
        self._marker.hide()

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self._drop_area()
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        self.canvas().keyReleased.disconnect(self._key_released)
        for item in (self._marker, self._band, self._area):
            self.canvas().scene().removeItem(item)
        self.deleteLater()

    def _hit(self, event: QgsMapMouseEvent) -> tuple[int, int] | None:
        """Serienummeret og punktnummeret fra 0 til det nærmeste punktet som kan dras."""
        place, best, found = event.mapPoint(), REACH * self.canvas().mapUnitsPerPixel(), None
        for group in self._chosen():
            if group.name not in CURVES and not is_area_point(group):
                continue
            for index, ne in enumerate(group.coordinates):
                north, east = self._finder.world(ne)
                distance = hypot(north - place.y(), east - place.x())
                if distance < best:
                    best, found = distance, (group.serial, index)
        return found

    def _can_choose(self, event: QgsMapMouseEvent) -> bool:
        """Om et klikk her velger en grense eller et punkt, som så kan dras."""
        place, pixel = event.mapPoint(), self.canvas().mapUnitsPerPixel()
        if self.locked:
            return False
        return bool(self._layers.curves_near(place, ON_LINE * pixel)) or (
            self._layers.area_point_near(place, REACH * pixel) is not None
        )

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
            cursors = Qt.CursorShape
            self.canvas().setCursor(cursors.PointingHandCursor if self._can_choose(event) else cursors.OpenHandCursor)
            return
        serial, index = found
        self._show_marker(self._session.document.by_serial[serial].coordinates[index], ALLOWED)
        self.canvas().setCursor(Qt.CursorShape.CrossCursor)

    def _try(self, event: QgsMapMouseEvent) -> None:
        try:
            result = self._session.preview(self._action, self._values(event))
        except FAILURES as error:
            color = REJECTED
            self.message.emit(f"Ikke lov her. {reason(error)}")
            self.rejected.emit(reason(error))
        else:
            color = ALLOWED
            self.message.emit(self._describe(result))
        target = self._target_ne
        self._draw(self._map_point(target) if target else event.mapPoint(), color)
        self._marker.setIconType(
            QgsVertexMarker.IconType.ICON_BOX if target else QgsVertexMarker.IconType.ICON_CIRCLE
        )

    def _values(self, event: QgsMapMouseEvent) -> dict:
        serial, index = self._grabbed
        point = event.mapPoint()
        self._target_ne = self._snap(point)
        if self._target_ne:
            # Nøyaktig samme sted i filen, ikke et avrundet sted like ved.
            til = list(self._session.document.to_world(self._target_ne))
        else:
            til = [Decimal(repr(point.y())), Decimal(repr(point.x()))]
        what = {"punkt": serial} if self._grabbed_point else {"kurve": serial, "punkt": index + 1}
        return {**what, "til": til}

    def _moving_points(self) -> list[tuple[int, int]]:
        document = self._session.document
        serial, index = self._grabbed
        return moving_points(document, document.groups.index(document.by_serial[serial]), index)

    def _snap(self, place: QgsPointXY) -> tuple[int, int] | None:
        """Punktet på en annen grense som det dratte punktet skal knyttes til, om noen er nær nok."""
        document = self._session.document
        if document.by_serial[self._grabbed[0]].name not in CURVES:
            return None
        moving, blocked = set(), {self._old}
        for number, i in self._moving_points():
            moving.add(number)
            # Nabopunktene på grensen selv ville gitt to like punkt etter hverandre.
            blocked.update(document.groups[number].coordinates[max(i - 1, 0) : i + 2])
        found = self._finder.nearest(
            place.y(), place.x(), REACH * self.canvas().mapUnitsPerPixel(),
            lambda number, ne: number not in moving and ne not in blocked,
        )
        return document.by_serial[found[0]].coordinates[found[1]] if found else None

    def _draw(self, to: QgsPointXY, color: QColor) -> None:
        """Vis hvor linjene vil gå på alle kurvene som følger med."""
        document = self._session.document
        self._band.reset(Qgis.GeometryType.Line)
        self._band.setStrokeColor(color)
        self._band.setLineStyle(
            Qt.PenStyle.SolidLine if color is ALLOWED else Qt.PenStyle.DashLine
        )
        part = 0
        for number, i in () if self._grabbed_point else self._moving_points():
            points = document.groups[number].coordinates
            for first in (i - 1, i):
                if first < 0 or first + 1 >= len(points):
                    continue
                for ne in points[first : first + 2]:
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


def _box(first: QgsPointXY, second: QgsPointXY) -> list[QgsPointXY]:
    """Hjørnene i boksen mellom to punkter."""
    box = QgsRectangle(first, second)
    west, east, south, north = box.xMinimum(), box.xMaximum(), box.yMinimum(), box.yMaximum()
    return [QgsPointXY(x, y) for x, y in ((west, south), (east, south), (east, north), (west, north))]
