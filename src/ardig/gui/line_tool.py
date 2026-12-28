"""Felles for verktøyene der brukeren klikker ut en linje."""

from __future__ import annotations

from decimal import Decimal

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal

from ..evaluation import FAILURES, ToolRun
from ..session import Session
from ..topology import EditRejected
from .layers import DocumentLayers
from .move_tool import ALLOWED, REACH, REJECTED, _reason
from .vertices import VertexFinder


class LineTool(QgsMapTool):
    """Klikk legger til punkt, og å dra flytter kartet.

    En underklasse sier hva linjen skal brukes til. Verktøyet er på til brukeren
    avslutter det, så flere linjer kan tegnes etter hverandre.
    """

    HELP = ""
    REFUSED = ""
    """Det meldingen begynner med når linjen ikke kan brukes."""

    finished = pyqtSignal(object)
    """Resultatet når linjen er brukt."""
    previewed = pyqtSignal(object)
    """Resultatet slik linjen er nå, eller None når den ikke kan brukes."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å tegne."""

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas)
        self._session, self._finder, self._layers = session, finder, layers
        self._pointer: QgsPointXY | None = None
        """Stedet pekeren var sist, mens en linje tegnes."""
        self._points: list[QgsPointXY] = []
        self._pressed: QPoint | None = None
        self.valid = False
        """Om linjen kan brukes slik den er nå."""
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

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Stedet på grensen like ved, og om det finnes. Uten et slikt sted er svaret punktet selv."""
        found = self._layers.nearest_boundary(point, REACH * self.canvas().mapUnitsPerPixel())
        return (point, False) if found is None else (found, True)

    def sketch(self, line: list[QgsPointXY]):
        """Resultatet med denne linjen, uten å endre dokumentet. Gir SosiError eller EditRejected."""
        raise NotImplementedError

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        """Bruk linjen."""
        raise NotImplementedError

    def add(self, point: QgsPointXY) -> None:
        self._points.append(self.snap(point)[0])

    def path(self, pointer: QgsPointXY | None = None) -> list[QgsPointXY]:
        """Linjen, med pekeren som siste punkt når den er oppgitt."""
        return [*self._points, *([] if pointer is None else [self.snap(pointer)[0]])]

    def shape(self, line: list[QgsPointXY]) -> list[QgsPointXY]:
        """Linjen slik den skal vises i kartet."""
        return line

    def start(self) -> None:
        self.cancel()
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.message.emit(self.HELP)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.canvas().panAction(event)
            return
        point, on_boundary = self.snap(event.mapPoint())
        self._marker.setCenter(point)
        self._marker.setVisible(on_boundary)
        self._pointer = event.mapPoint()
        self.refresh()

    def refresh(self) -> None:
        """Vis linjen til pekeren på nytt."""
        if self._points:
            self._preview(self.path(self._pointer))

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.finish(event.mapPoint())
        elif event.button() == Qt.MouseButton.LeftButton and self._pressed is not None:
            pressed, self._pressed = self._pressed, None
            if event.pixelPoint() != pressed:
                self.canvas().panActionEnd(event.pixelPoint())
                return
            self.add(event.mapPoint())
            if self._points:
                self._preview(self.path())

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        # Det første av de to klikkene har alt lagt til punktet.
        self._pressed = None
        if event.button() == Qt.MouseButton.LeftButton:
            self.finish()

    def finish(self, last: QgsPointXY | None = None) -> None:
        """Bruk linjen. Når den ikke er hel uten, er ``last`` det siste punktet."""
        if not self._points:
            return
        if last is not None:
            try:
                self.sketch(self.path())
            except FAILURES:
                before = [*self._points]
                self.add(last)
                self.finish()
                if self._points:
                    self._points = before  # linjen kunne ikke brukes, så brukeren tegner videre
                return
        try:
            result = self.run(self.path())
        except FAILURES as error:
            self._preview(self.path())
            self.message.emit(f"{self.REFUSED}. {_reason(error)}")
            return
        self.cancel()
        self.finished.emit(result)

    def remove_last(self) -> None:
        if self._points:
            self._points.pop()
            self._preview(self.path())

    def cancel(self) -> None:
        self._points, self._pointer, self._pressed, self.valid = [], None, None, False
        self._band.reset(Qgis.GeometryType.Line)
        self._marker.hide()

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        for item in (self._marker, self._band):
            self.canvas().scene().removeItem(item)
        self.deleteLater()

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
                self.message.emit(self.HELP)
            else:
                self.left.emit()

    def _preview(self, line: list[QgsPointXY]) -> None:
        """Vis linjen, og hel strek når den kan brukes."""
        color, result = ALLOWED, None
        try:
            result = self.sketch(line)
        except FAILURES as error:
            if isinstance(error, EditRejected):
                color = REJECTED
            if len(line) > 1:
                self.message.emit(_reason(error))
        self.valid = result is not None
        self._band.reset(Qgis.GeometryType.Line)
        self._band.setStrokeColor(color)
        self._band.setLineStyle(Qt.PenStyle.SolidLine if self.valid else Qt.PenStyle.DashLine)
        for point in self.shape(line):
            self._band.addPoint(point)
        self.previewed.emit(result)


class SurfaceTool(LineTool):
    """Et verktøy som lager en ny flate av en som finnes."""

    surface = 0
    """Gruppenummeret til flaten linjen deler eller ligger i."""
    new_class: dict[str, str] | None = None
    """Egenskapene den nye flaten får. None gir den de samme som flaten den kommer fra."""


def line_values(line: list[QgsPointXY]) -> list[Decimal]:
    """Nord og øst for hvert punkt, slik verktøyene i kjernen vil ha dem."""
    return [Decimal(repr(value)) for point in line for value in (point.y(), point.x())]
