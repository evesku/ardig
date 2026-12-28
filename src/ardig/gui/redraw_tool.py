"""Tegn en del av grensen på nytt, med kontroll og arealer mens linjen tegnes."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import pairwise
from math import sqrt

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import Qt

from ..evaluation import FAILURES, ToolRun
from ..session import Session
from ..sosi import Document
from ..topology import CURVES, NE
from .layers import DocumentLayers
from .line_tool import LineTool, line_values
from .move_tool import ALLOWED, REACH, REJECTED
from .vertices import VertexFinder


class RedrawTool(LineTool):
    """Linjen tegnes over den gamle grensen, og det som stikker utenfor klippes bort.

    Bare endene festes til grensene. Ellers ville en liten retting bli trukket
    tilbake til den gamle grensen.
    """

    HELP = "Tegn den nye grensen over den gamle. Begynn og slutt på grensen, eller kryss den. Esc avslutter"
    REFUSED = "Ikke tegnet om"

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas, session, finder)
        self._layers = layers
        self._pointer: QgsPointXY | None = None
        """Stedet for et høyreklikk."""
        # Den nye tegnes øverst, så bare det som forsvinner er rødt.
        self._old = self._make_band(REJECTED, 2, Qt.PenStyle.DashLine)
        self._new = self._make_band(ALLOWED, 4, Qt.PenStyle.SolidLine)
        self.previewed.connect(self.show_result)

    def _make_band(self, color, width: int, style) -> QgsRubberBand:
        band = QgsRubberBand(self.canvas(), Qgis.GeometryType.Line)
        band.setStrokeColor(color)
        band.setWidth(width)
        band.setLineStyle(style)
        return band

    def add(self, point: QgsPointXY) -> None:
        if self._points:
            self._points.append(point)
            return
        self._points.append(self.snap(point)[0])
        self.message.emit("Klikk ut den nye grensen. Høyreklikk der den skal slutte")

    def path(self, pointer: QgsPointXY | None = None) -> list[QgsPointXY]:
        line = [*self._points, *([] if pointer is None else [pointer])]
        return line if len(line) < 2 else [*line[:-1], self.snap(line[-1])[0]]

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Nærmeste punkt på en grense, ellers nærmeste sted på et linjestykke."""
        reach = REACH * self.canvas().mapUnitsPerPixel()
        vertices, places = [], []
        for curve in self._layers.curves_near(point, reach).values():
            vertex, *_, distance = curve.closestVertex(point)
            vertices.append((distance, vertex))
            distance, place, *_ = curve.closestSegmentWithContext(point)
            places.append((distance, place))
        for found in (vertices, places):
            distance, place = min(found, key=lambda item: item[0], default=(-1, point))
            if distance >= 0 and sqrt(distance) < reach:
                return QgsPointXY(place), True
        return point, False

    def canvasReleaseEvent(self, event) -> None:
        self._pointer = event.mapPoint()
        super().canvasReleaseEvent(event)
        self._pointer = None

    def finish(self) -> None:
        """Bruk linjen. Når den ikke er hel uten, er stedet for høyreklikket det siste punktet."""
        if self._points and self._pointer is not None:
            try:
                self.sketch(self.path())
            except FAILURES:
                self._points.append(self._pointer)
                self._pointer = None
                super().finish()
                if self._points:
                    self._points.pop()  # linjen kunne ikke brukes, så brukeren tegner videre
                return
        super().finish()

    def cancel(self) -> None:
        super().cancel()
        for band in (self._new, self._old):
            band.reset(Qgis.GeometryType.Line)

    def dispose(self) -> None:
        super().dispose()
        for band in (self._new, self._old):
            self.canvas().scene().removeItem(band)

    def sketch(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.preview("tegn-om", {"linje": line_values(line)})

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("tegn-om", {"linje": line_values(line)})

    def show_result(self, result: ToolRun | None) -> None:
        """Vis linjestykkene som blir nye, og dem som forsvinner."""
        before = self._session.document
        old, new = (set(), set()) if result is None else _changed_segments(before, result.document)
        for band, segments in ((self._new, new - old), (self._old, old - new)):
            band.reset(Qgis.GeometryType.Line)
            for number, segment in enumerate(segments):
                for place in segment:
                    north, east = self._finder.world(place)
                    band.addPoint(QgsPointXY(east, north), True, number)


Segments = set[tuple[NE, NE]]


def _changed_segments(before: Document, after: Document) -> tuple[Segments, Segments]:
    """Linjestykkene i kurvene som er ulike i de to dokumentene."""
    changed = [
        (old, new)
        for old, new in zip(before.groups, after.groups)
        if old is not new and new.name in CURVES
    ]
    return _segments(old for old, _ in changed), _segments(new for _, new in changed)


def _segments(curves: Iterable) -> Segments:
    return {(min(pair), max(pair)) for curve in curves for pair in pairwise(curve.coordinates)}
