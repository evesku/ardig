"""Tegn en del av grensen på nytt, med kontroll og arealer mens linjen tegnes."""

from __future__ import annotations

from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import Qt

from ...builtin import EXTENDED
from ...evaluation import FAILURES, ToolRun
from ...redraw import changed_segments
from ...session import Session
from ..common import ALLOWED, REJECTED
from ..view.layers import DocumentLayers
from .line_tool import LineTool, line_values
from ..vertices import VertexFinder


def extends(result: ToolRun) -> bool:
    """Om linjen forlenger en grense i stedet for å tegne om en del av den."""
    return result.messages[0].startswith(EXTENDED)


class RedrawTool(LineTool):
    """Linjen tegnes over den gamle grensen, og det som stikker utenfor klippes bort.

    Bare endene festes til grensene. Ellers ville en liten retting bli trukket
    tilbake til den gamle grensen.
    """

    HELP = "Tegn den nye grensen over den gamle. Begynn og slutt på grensen, eller kryss den. Fra en løs ende forlenges grensen. Esc avslutter"
    REFUSED = "Ikke tegnet om"
    STOPS = False  # Den nye linjen går ofte tett ved den gamle.

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas, session, finder, layers)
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

    def finish(self, last: QgsPointXY | None = None) -> None:
        """En forlengelse slutter der brukeren klikker, ikke ved det siste punktet før."""
        if self._points and last is not None and self._extends(self.path(last)):
            self.add(last)
            last = None
        super().finish(last)

    def _extends(self, line: list[QgsPointXY]) -> bool:
        try:
            return extends(self.sketch(line))
        except FAILURES:
            return False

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
        old, new = (set(), set()) if result is None else changed_segments(before, result.document)
        for band, segments in ((self._new, new - old), (self._old, old - new)):
            band.reset(Qgis.GeometryType.Line)
            for number, segment in enumerate(segments):
                for place in segment:
                    north, east = self._finder.world(place)
                    band.addPoint(QgsPointXY(east, north), True, number)
