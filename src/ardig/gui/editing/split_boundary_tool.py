"""Del en grense i to med et klikk."""

from __future__ import annotations

from decimal import Decimal

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ...evaluation import FAILURES, ToolRun
from ...node import find_crossing
from ...session import Session
from ...sosi import Document, Group
from ...topology import CURVES
from ..common import ALLOWED, REACH, reason
from ..view.layers import DocumentLayers
from ..vertices import VertexFinder

HELP = "Klikk på grensen der den skal deles. Alt+klikk deler uten knutepunkt. Ctrl+Z angrer. Esc avslutter"


LOOSE = "del-grense-løs"


class SplitBoundaryTool(QgsMapTool):
    """Stedet der grensen deles vises, med den ene delen heltrukken og den andre stiplet.

    Nær et punkt på grensen deles den i punktet. Å dra flytter kartet.
    """

    finished = pyqtSignal(object)
    """Resultatet når en grense er delt."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å dele grenser."""

    HELP = HELP
    REFUSED = "Ikke delt"
    UNABLE = "Kan ikke deles her"

    def __init__(self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers):
        super().__init__(canvas)
        self._session, self._finder, self._layers = session, finder, layers
        self._start: QPoint | None = None
        self._marker = QgsVertexMarker(canvas)
        self._marker.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        self._marker.setIconSize(14)
        self._marker.setPenWidth(3)
        self._marker.setColor(ALLOWED)
        self._marker.hide()
        self._bands = [self._band(Qt.PenStyle.SolidLine), self._band(Qt.PenStyle.DashLine)]
        canvas.keyPressed.connect(self._key_pressed)

    def _band(self, style) -> QgsRubberBand:
        band = QgsRubberBand(self.canvas(), Qgis.GeometryType.Line)
        band.setStrokeColor(ALLOWED)
        band.setLineStyle(style)
        band.setWidth(3)
        return band

    def start(self) -> None:
        self.cancel()
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(self.HELP)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pixelPoint()

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        self.canvasPressEvent(event)

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.canvas().panAction(event)
        else:
            self._point_at(event.mapPoint(), self._tool(event))

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        start, self._start = self._start, None
        if event.pixelPoint() != start:
            self.canvas().panActionEnd(event.pixelPoint())
            return
        values = self._values(event.mapPoint())
        if values is None:
            self.message.emit(self.HELP)
            return
        try:
            result = self._session.run(self._tool(event), values)
        except FAILURES as error:
            self.message.emit(f"{self.REFUSED}. {reason(error)}")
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
        for item in (self._marker, *self._bands):
            self.canvas().scene().removeItem(item)
        self.deleteLater()

    def _key_pressed(self, event) -> None:
        if self.isActive() and event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return LOOSE if event.modifiers() & Qt.KeyboardModifier.AltModifier else "del-grense"

    def _values(self, point: QgsPointXY) -> dict | None:
        """Grensen under pekeren og stedet på den, eller None."""
        pixel = self.canvas().mapUnitsPerPixel()
        document = self._session.document
        vertex = self._finder.nearest(point.y(), point.x(), REACH * pixel)
        if vertex:
            # Nøyaktig punktet i filen, ikke et avrundet sted like ved.
            serial, index = vertex
            ne = document.by_serial[serial].coordinates[index]
            # Ender en annen grense i punktet, deles den som går forbi.
            for number in document.groups_at(ne):
                curve = document.groups[number]
                if curve.name in CURVES and ne in curve.coordinates[1:-1]:
                    serial = curve.serial
                    break
            return {"kurve": serial, "sted": list(document.to_world(ne))}
        near = self._layers.curves_near(point, REACH * pixel)
        if not near:
            return None
        serial = min(near, key=lambda number: near[number].closestSegmentWithContext(point)[0])
        found = near[serial].closestSegmentWithContext(point)[1]
        return {"kurve": serial, "sted": [Decimal(repr(found.y())), Decimal(repr(found.x()))]}

    def _point_at(self, point: QgsPointXY, tool: str) -> None:
        values = self._values(point)
        self.setCursor(Qt.CursorShape.OpenHandCursor if values is None else Qt.CursorShape.PointingHandCursor)
        self._clear()
        if values is None:
            self.message.emit(self.HELP)
            return
        try:
            result = self._session.preview(tool, values)
        except FAILURES as error:
            self.message.emit(f"{self.UNABLE}. {reason(error)}")
            return
        self.message.emit(self._show(result, values, tool))

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        """Tegn hva et klikk vil gjøre, og gi meldingen om det."""
        first, second = (part.coordinates for part in self._parts(result.document, values["kurve"]))
        for band, part in zip(self._bands, (first, second)):
            self._line(band, part)
        self._mark(next(ne for ne in (first[-1], first[0]) if ne in (second[0], second[-1])))
        if tool == LOOSE:
            return "Klikk for å dele grensen her, uten knutepunkt"
        return "Klikk for å dele grensen her. Flatene er de samme. Alt+klikk deler uten knutepunkt"

    def _line(self, band: QgsRubberBand, points) -> None:
        for ne in points:
            band.addPoint(self._map_point(ne))

    def _mark(self, ne: tuple[int, int]) -> None:
        self._marker.setCenter(self._map_point(ne))
        self._marker.show()

    def _parts(self, after: Document, serial: int) -> list[Group]:
        """De to grensene som møtes der det deles eller løsnes."""
        before = self._session.document
        if len(after.by_serial) > len(before.by_serial):
            return [after.by_serial[serial], after.by_serial[max(after.by_serial)]]
        changed = [new for old, new in zip(before.groups, after.groups) if old is not new]
        return sorted(changed, key=lambda group: group.serial != serial)

    def _clear(self) -> None:
        self._marker.hide()
        for band in self._bands:
            band.reset(Qgis.GeometryType.Line)

    def _map_point(self, ne: tuple[int, int]) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)


class _NodeTool(SplitBoundaryTool):
    """Et verktøy som virker der en grense slutter."""

    def _node(self, point: QgsPointXY) -> tuple[int, tuple[int, int]] | None:
        """Grensen som slutter i punktet under pekeren, og punktet."""
        found = self._finder.nearest(point.y(), point.x(), REACH * self.canvas().mapUnitsPerPixel())
        if not found:
            return None
        document = self._session.document
        ne = document.by_serial[found[0]].coordinates[found[1]]
        for number in document.groups_at(ne):
            curve = document.groups[number]
            if curve.name in CURVES and ne in (curve.coordinates[0], curve.coordinates[-1]):
                return curve.serial, ne
        return None


class JoinBoundaryTool(_NodeTool):
    """Klikk der to grenser møtes ende mot ende, så blir de én."""

    HELP = "Klikk der to grenser møtes ende mot ende. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ikke slått sammen"
    UNABLE = "Kan ikke slås sammen her"

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return "slå-sammen-grenser"

    def _values(self, point: QgsPointXY) -> dict | None:
        found = self._node(point)
        return found and {"sted": list(self._session.document.to_world(found[1]))}

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        node = self._session.document.from_world(*values["sted"])
        joined = (result.document.groups[i] for i in result.document.groups_at(node))
        self._line(self._bands[0], next(group for group in joined if group.name in CURVES).coordinates)
        self._mark(node)
        return "Klikk for å slå sammen grensene her"


class LoosenTool(_NodeTool):
    """Klikk der to grenser møtes ende mot ende, så slipper de taket i hverandre."""

    HELP = "Klikk der to grenser møtes ende mot ende, så løsnes de. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ikke løsnet"
    UNABLE = "Kan ikke løsnes her"

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return LOOSE

    def _values(self, point: QgsPointXY) -> dict | None:
        found = self._node(point)
        return found and {"kurve": found[0], "sted": list(self._session.document.to_world(found[1]))}

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        super()._show(result, values, tool)
        return "Klikk for å løsne endene her"


class AddPointTool(SplitBoundaryTool):
    """Klikk på en grense for å sette inn et punkt der."""

    HELP = "Klikk på grensen der det nye punktet skal være. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ikke satt inn"
    UNABLE = "Kan ikke settes inn her"

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return "legg-til-punkt"

    def _values(self, point: QgsPointXY) -> dict | None:
        near = self._layers.curves_near(point, REACH * self.canvas().mapUnitsPerPixel())
        if not near:
            return None
        serial = min(near, key=lambda number: near[number].closestSegmentWithContext(point)[0])
        found = near[serial].closestSegmentWithContext(point)[1]
        return {"kurve": serial, "sted": [Decimal(repr(found.y())), Decimal(repr(found.x()))]}

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        serial = values["kurve"]
        new = result.document.by_serial[serial].coordinates
        for ne in set(new) - set(self._session.document.by_serial[serial].coordinates):
            self._mark(ne)
        self._line(self._bands[0], new)
        return "Klikk for å sette inn et punkt her"


class SetNodeTool(SplitBoundaryTool):
    """Klikk i krysset mellom grenser som ikke har knutepunkt, så deles de der."""

    HELP = "Klikk der grensene krysser hverandre. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ikke satt"
    UNABLE = "Kan ikke settes her"

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return "sett-knutepunkt"

    def _values(self, point: QgsPointXY) -> dict | None:
        document = self._session.document
        reach = REACH * self.canvas().mapUnitsPerPixel() / float(document.unit)
        place = find_crossing(document, document.from_world(Decimal(repr(point.y())), Decimal(repr(point.x()))), reach)
        return place and {"sted": list(document.to_world(place))}

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        self._mark(self._session.document.from_world(*values["sted"]))
        return "Klikk for å sette knutepunkt her"


class RemoveNodeTool(_NodeTool):
    """Klikk på et knutepunkt, så går grensene tvers over det."""

    HELP = "Klikk på knutepunktet der grensene krysser. Ctrl+Z angrer. Esc avslutter"
    REFUSED = "Ikke fjernet"
    UNABLE = "Kan ikke fjernes her"

    def _tool(self, event: QgsMapMouseEvent) -> str:
        return "fjern-knutepunkt"

    def _values(self, point: QgsPointXY) -> dict | None:
        found = self._node(point)
        return found and {"sted": list(self._session.document.to_world(found[1]))}

    def _show(self, result: ToolRun, values: dict, tool: str) -> str:
        changed = [
            group
            for group in result.document.groups
            if group.name in CURVES and group not in self._session.document.groups
        ]
        for band, group in zip(self._bands, changed):
            self._line(band, group.coordinates)
        self._mark(self._session.document.from_world(*values["sted"]))
        return "Klikk for å fjerne knutepunktet her"
