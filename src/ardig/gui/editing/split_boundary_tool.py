"""Del en grense i to med et klikk."""

from __future__ import annotations

from decimal import Decimal

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ...evaluation import FAILURES
from ...session import Session
from ...topology import CURVES
from ..common import ALLOWED, REACH, reason
from ..view.layers import DocumentLayers
from ..vertices import VertexFinder

HELP = "Klikk på grensen der den skal deles. Ctrl+Z angrer. Esc avslutter"


class SplitBoundaryTool(QgsMapTool):
    """Stedet der grensen deles vises, med den ene delen heltrukken og den andre stiplet.

    Nær et punkt på grensen deles den i punktet. Å dra flytter kartet.
    """

    finished = pyqtSignal(object)
    """Resultatet når en grense er delt."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å dele grenser."""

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
        values = self._values(event.mapPoint())
        if values is None:
            self.message.emit(HELP)
            return
        try:
            result = self._session.run("del-grense", values)
        except FAILURES as error:
            self.message.emit(f"Ikke delt. {reason(error)}")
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

    def _point_at(self, point: QgsPointXY) -> None:
        values = self._values(point)
        self.setCursor(Qt.CursorShape.OpenHandCursor if values is None else Qt.CursorShape.PointingHandCursor)
        self._clear()
        if values is None:
            self.message.emit(HELP)
            return
        try:
            result = self._session.preview("del-grense", values)
        except FAILURES as error:
            self.message.emit(f"Kan ikke deles her. {reason(error)}")
            return
        new = max(result.document.by_serial)
        parts = [result.document.by_serial[serial] for serial in (values["kurve"], new)]
        for band, part in zip(self._bands, parts):
            for ne in part.coordinates:
                band.addPoint(self._map_point(ne))
        self._marker.setCenter(self._map_point(parts[0].coordinates[-1]))
        self._marker.show()
        self.message.emit("Klikk for å dele grensen her. Flatene er de samme")

    def _clear(self) -> None:
        self._marker.hide()
        for band in self._bands:
            band.reset(Qgis.GeometryType.Line)

    def _map_point(self, ne: tuple[int, int]) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)
