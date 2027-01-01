"""Felles for verktøyene der brukeren klikker ut en linje."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from time import perf_counter

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QPoint, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import QApplication

from ...edges import AROUND_PLACE, unclear_stretches
from ...evaluation import FAILURES, ToolRun
from ...habits import Habits
from ...session import Session
from ...sosi import Document
from ...topology import EditRejected
from ...uncertain import mark_uncertain
from .. import edge_picture
from ..common import ALLOWED, REACH, REJECTED, reason
from ..view.layers import DocumentLayers
from ..vertices import VertexFinder
from .pattern_model import PatternModel
from .suggestion import Suggestion


PAN_HELP = "Dra med midtre museknapp, eller hold Shift og dra, for å flytte kartet"
SLOW = 0.03
"""Tar kontrollen av linjen lenger enn dette, i sekunder, venter den til pekeren hviler."""
REST = 80
"""Så lenge må pekeren hvile, i millisekunder."""


class LineTool(QgsMapTool):
    """Venstre knapp legger til et punkt der den trykkes ned, også når musen er i bevegelse.

    Kartet flyttes ved å dra med midtre knapp, som QGIS tar seg av, eller med Shift og venstre knapp.

    En underklasse sier hva linjen skal brukes til. Verktøyet er på til brukeren
    avslutter det, så flere linjer kan tegnes etter hverandre.
    """

    HELP = ""
    REFUSED = ""
    """Det meldingen begynner med når linjen ikke kan brukes."""
    SUGGESTS = True
    """Om det kan foreslås hvordan linjen går videre."""
    STOPS = True
    """Om forslaget skal slutte på den første grensen det møter."""

    finished = pyqtSignal(object)
    """Resultatet når linjen er brukt."""
    previewed = pyqtSignal(object)
    """Resultatet slik linjen er nå, eller None når den ikke kan brukes."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren vil slutte å tegne."""
    suggestion_changed = pyqtSignal()
    """Et forslag vises, eller er borte."""

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas)
        self._session, self._finder, self._layers = session, finder, layers
        self._pointer: QgsPointXY | None = None
        """Stedet pekeren var sist, mens en linje tegnes."""
        self._points: list[QgsPointXY] = []
        self._pan_start: QPoint | None = None
        """Der kartet ble grepet med Shift og venstre knapp."""
        self.valid = False
        """Om linjen kunne brukes sist den ble kontrollert."""
        self._took = 0.0
        """Hvor lang tid den siste kontrollen av linjen tok, i sekunder."""
        self._resting = QTimer(self)
        self._resting.setSingleShot(True)
        self._resting.setInterval(REST)
        self._resting.timeout.connect(self._rested)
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
        self.suggest = False
        """Om brukeren vil ha forslag."""
        self.model: PatternModel | None = None
        """Bildemodellen forslagene skal bruke, når brukeren vil det."""
        self.unclear = False
        """Om det også skal foreslås ved utydelige kanter."""
        self.mark_unsure = False
        """Om nye usikre strekk skal få synbarhet 3."""
        self._accepted: list[tuple[int, int]] = []
        """Antall punkt før og etter hvert forslag som er godtatt, så det kan fjernes samlet."""
        self._suggestion = (
            Suggestion(
                canvas, self._accept, self.stops_at if self.STOPS else None, self.gap, Habits(session.document), self
            )
            if self.SUGGESTS
            else None
        )
        if self._suggestion:
            self._suggestion.changed.connect(self.suggestion_changed)

    @property
    def suggesting(self) -> bool:
        """Om det vises et forslag som kan godtas."""
        return self._suggestion is not None and bool(self._suggestion.points)

    @property
    def forked(self) -> bool:
        """Om det vises to forslag, ved et veiskille."""
        return self._suggestion is not None and bool(self._suggestion.other)

    def take_suggestion(self, other: bool = False) -> None:
        if self._suggestion:
            self._suggestion.take(other)

    def suggestion_keys(self, keys: Callable[[], tuple[str, str]]) -> None:
        """Gi tastene som godtar forslagene, til å skrive ved dem."""
        if self._suggestion:
            self._suggestion.keys = keys

    @property
    def drawing(self) -> bool:
        return bool(self._points)

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Stedet på grensen like ved, og om det finnes. Uten et slikt sted er svaret punktet selv."""
        return self._layers.nearest_boundary(point, REACH * self.canvas().mapUnitsPerPixel())

    def stops_at(self, point: QgsPointXY, reach: float) -> tuple[QgsPointXY, bool]:
        """Stedet et forslag skal slutte på når det kommer innenfor ``reach``, og om det finnes et."""
        return self._layers.nearest_boundary(point, reach)

    def gap(self, point: QgsPointXY, reach: float) -> float | None:
        """Avstanden til nærmeste sted et forslag kan slutte, eller None når det ikke er noe innenfor ``reach``."""
        return self._layers.boundary_distance(point, reach)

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
        self.message.emit(f"{self.HELP}. {PAN_HELP}")

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._pan_start = event.pixelPoint()
            return
        self.add(event.mapPoint())
        if self._points:
            self._preview(self.path())
            self.propose()

    def propose(self) -> None:
        """Foreslå fortsettelsen på nytt, eller fjern forslaget."""
        if self._suggestion is None:
            return
        self._suggestion.use(self.model)
        self._suggestion.unclear = self.unclear
        if not self.suggest:
            self._suggestion.clear()
        else:
            self._suggestion.propose(self._points)  # Uten et flybilde kommer det ikke noe forslag.

    def _accept(self, points: list[QgsPointXY]) -> None:
        before = len(self._points)
        self._points.extend(points)
        self._accepted.append((before, len(self._points)))
        self._preview(self.path())
        self.propose()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if self._pan_start is not None:
            self.canvas().panAction(event)
            return
        point, on_boundary = self.snap(event.mapPoint())
        self._marker.setCenter(point)
        self._marker.setVisible(on_boundary)
        self._pointer = event.mapPoint()
        if self._points and self._took > SLOW:
            # Linjen følger pekeren med en gang, uansett hvor lang den er.
            self._draw(self.path(self._pointer))
            self._resting.start()
        else:
            self.refresh()

    def _rested(self) -> None:
        if self._pointer is not None:
            self.refresh()

    def refresh(self) -> None:
        """Vis linjen til pekeren på nytt."""
        if self._points:
            self._preview(self.path(self._pointer))

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.finish(event.mapPoint())
        elif event.button() == Qt.MouseButton.LeftButton and self._pan_start is not None:
            start, self._pan_start = self._pan_start, None
            if event.pixelPoint() != start:
                self.canvas().panActionEnd(event.pixelPoint())

    def canvasDoubleClickEvent(self, event: QgsMapMouseEvent) -> None:
        # Det første av de to klikkene har alt lagt til punktet.
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.canvasPressEvent(event)
        elif event.button() == Qt.MouseButton.LeftButton:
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
                    self.propose()
                return
        try:
            line = self.path()
            result = self._run(line)
        except FAILURES as error:
            self._preview(self.path())
            self.message.emit(f"{self.REFUSED}. {reason(error)}")
            return
        if self._suggestion:
            self._suggestion.save(line)
        self.cancel()
        self.finished.emit(result)

    def _run(self, line: list[QgsPointXY]) -> ToolRun:
        """Bruk linjen, og merk de usikre strekkene i samme steg når brukeren vil det."""
        if not self.mark_unsure:
            return self.run(line)
        stretches = self._unclear(line)
        if stretches is None:
            result = self.run(line)
            return replace(result, messages=(*result.messages, "Kanten er ikke vurdert, for det mangler et flybilde"))
        marked = 0.0

        def finish(before: Document, after: Document) -> Document:
            nonlocal marked
            drawn = [before.from_world(repr(point.y()), repr(point.x())) for point in line]
            after, marked = mark_uncertain(before, after, drawn, stretches)
            return after

        self._session.finish_run = finish
        try:
            result = self.run(line)
        finally:
            self._session.finish_run = None
        text = f"{marked:.0f} m har fått synbarhet 3" if marked else "Ingen usikre strekk på minst 10 m"
        return replace(result, messages=(*result.messages, text))

    def _unclear(self, line: list[QgsPointXY]) -> list[tuple[float, float]] | None:
        """Strekningene der kanten er utydelig i flybildet, eller None når de ikke kan vurderes."""
        layer = edge_picture.background(self.canvas())
        if layer is None or len(line) < 2:
            return None
        places = [(point.x(), point.y()) for point in line]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            picture = edge_picture.along(
                self.canvas().mapSettings().destinationCrs(), layer, places, AROUND_PLACE + 5
            )
            return None if picture is None else unclear_stretches(picture, places)
        finally:
            QApplication.restoreOverrideCursor()

    def remove_last(self) -> None:
        if self._points:
            if self._accepted and self._accepted[-1][1] == len(self._points):
                del self._points[self._accepted.pop()[0] :]
            else:
                self._points.pop()
            self._preview(self.path())
            self.propose()

    def cancel(self) -> None:
        self._points, self._pointer, self._pan_start, self.valid = [], None, None, False
        self._resting.stop()
        self._took = 0.0
        self._band.reset(Qgis.GeometryType.Line)
        self._marker.hide()
        self._accepted = []
        if self._suggestion:
            self._suggestion.clear()
            self._suggestion.forget()

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def dispose(self) -> None:
        """Fjern verktøyet og det som er tegnet. Ellers eier kartet det, og dokumentet blir i minnet."""
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        for item in (self._marker, self._band):
            self.canvas().scene().removeItem(item)
        if self._suggestion:
            self._suggestion.dispose()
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
        self._resting.stop()
        color, result, began = ALLOWED, None, perf_counter()
        try:
            result = self.sketch(line)
        except FAILURES as error:
            if isinstance(error, EditRejected):
                color = REJECTED
            if len(line) > 1:
                self.message.emit(reason(error))
        self.valid = result is not None
        self._band.setStrokeColor(color)
        self._band.setLineStyle(Qt.PenStyle.SolidLine if self.valid else Qt.PenStyle.DashLine)
        self._draw(line)
        self.previewed.emit(result)
        self._took = perf_counter() - began

    def _draw(self, line: list[QgsPointXY]) -> None:
        """Vis linjen med fargen og streken den har, uten å kontrollere den."""
        self._band.reset(Qgis.GeometryType.Line)
        points = self.shape(line)
        for number, point in enumerate(points, 1):
            self._band.addPoint(point, number == len(points))


class SurfaceTool(LineTool):
    """Et verktøy som lager en ny flate av en som finnes."""

    surface = 0
    """Gruppenummeret til flaten linjen deler."""
    new_class: dict[str, str] | None = None
    """Egenskapene den nye flaten får. None gir den de samme som flaten den tar mest av."""


def line_values(line: list[QgsPointXY]) -> list[Decimal]:
    """Nord og øst for hvert punkt, slik verktøyene i kjernen vil ha dem."""
    return [Decimal(repr(value)) for point in line for value in (point.y(), point.x())]
