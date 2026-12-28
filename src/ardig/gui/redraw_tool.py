"""Tegn en del av en grense på nytt, med kontroll og arealer mens linjen tegnes."""

from __future__ import annotations

from math import sqrt

from qgis.core import QgsFeatureRequest, QgsGeometry, QgsPointXY, QgsRectangle
from qgis.gui import QgsMapCanvas

from ..evaluation import ToolRun
from ..redraw import nearest_curve
from ..session import Session
from ..sosi import SosiError
from .layers import DocumentLayers
from .line_tool import LineTool, line_values
from .move_tool import REACH
from .vertices import VertexFinder


class RedrawTool(LineTool):
    """Den første og den siste enden festes til samme grense.

    Punktene mellom festes ikke. Ellers ville en liten retting bli trukket
    tilbake til den gamle grensen.
    """

    HELP = "Klikk på en grense der den nye delen skal begynne. Esc avslutter"
    REFUSED = "Ikke tegnet om"

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas, session, finder)
        self._layers = layers
        self._curves: dict[int, QgsGeometry] = {}
        """Grensene som går gjennom stedet der linjen starter, etter serienummer."""

    def add(self, point: QgsPointXY) -> None:
        if self._points:
            self._points.append(point)
            return
        place, found = self.snap(point)
        if not found:
            self.message.emit("Begynn på en grense")
            return
        self._curves = self._curves_near(place, float(self._session.document.unit))
        self._points.append(place)
        self.message.emit("Klikk ut den nye grensen, og avslutt på grensen du begynte på")

    def path(self, pointer: QgsPointXY | None = None) -> list[QgsPointXY]:
        line = [*self._points, *([] if pointer is None else [pointer])]
        return line if len(line) < 2 else [*line[:-1], self.snap(line[-1])[0]]

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Nærmeste punkt på grensen, ellers nærmeste sted på et linjestykke."""
        reach = REACH * self.canvas().mapUnitsPerPixel()
        curves = self._curves if self._points else self._curves_near(point, reach)
        vertices, places = [], []
        for curve in curves.values():
            vertex, *_, distance = curve.closestVertex(point)
            vertices.append((distance, vertex))
            distance, place, *_ = curve.closestSegmentWithContext(point)
            places.append((distance, place))
        for found in (vertices, places):
            distance, place = min(found, key=lambda item: item[0], default=(-1, point))
            if distance >= 0 and sqrt(distance) < reach:
                return QgsPointXY(place), True
        return point, False

    def sketch(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.preview("tegn-om", self._values(line))

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("tegn-om", self._values(line))

    def _values(self, line: list[QgsPointXY]) -> dict:
        document, values = self._session.document, line_values(line)
        places = [document.from_world(n, e) for n, e in zip(values[::2], values[1::2])]
        curve = nearest_curve(document, self._curves, places)
        if curve is None:
            raise SosiError("Klikk ut den nye grensen, og avslutt på grensen du begynte på")
        return {"kurve": curve, "linje": values}

    def _curves_near(self, point: QgsPointXY, reach: float) -> dict[int, QgsGeometry]:
        area = QgsRectangle(point, point)
        area.grow(reach)
        request = QgsFeatureRequest(area)
        curves = {f["serie"]: f.geometry() for f in self._layers.curves.getFeatures(request)}
        return {
            serial: curve
            for serial, curve in curves.items()
            if 0 <= curve.closestSegmentWithContext(point)[0] <= reach**2
        }
