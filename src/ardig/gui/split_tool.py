"""Tegn en linje over en flate for å dele den, med arealene mens linjen tegnes."""

from __future__ import annotations

from math import sqrt

from qgis.core import QgsGeometry, QgsPointXY

from ..evaluation import ToolRun
from ..extensions import ToolResult
from .line_tool import LineTool, line_values
from .move_tool import REACH


class SplitTool(LineTool):
    HELP = "Klikk ut linjen fra grense til grense. Høyreklikk eller Enter deler, Esc avbryter"
    REFUSED = "Ikke delt"

    def begin(self, surface: int, outline: QgsGeometry) -> None:
        """Gjør klar til å dele flaten med dette serienummeret."""
        self._surface, self._outline = surface, outline
        self.start()

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Nærmeste punkt på en grense, ellers nærmeste sted på flatens egen grense."""
        reach = REACH * self.canvas().mapUnitsPerPixel()
        if found := self._finder.nearest(point.y(), point.x(), reach):
            serial, index = found
            north, east = self._finder.world(self._session.document.by_serial[serial].coordinates[index])
            return QgsPointXY(east, north), True
        distance, nearest, *_ = self._outline.closestSegmentWithContext(point)
        if 0 <= distance and sqrt(distance) < reach:
            return QgsPointXY(nearest), True
        return point, False

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("del", self._values(line))

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("del", self._values(line))

    def _values(self, line: list[QgsPointXY]) -> dict:
        return {"flate": self._surface, "linje": line_values(line)}
