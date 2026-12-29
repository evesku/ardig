"""Tegn grenser og sett punkt der flatene ikke er dannet."""

from __future__ import annotations

from qgis.core import QgsPointXY

from ..evaluation import FAILURES, ToolRun
from ..extensions import ToolResult
from .line_tool import LineTool, SurfaceTool, line_values
from .move_tool import _reason


class BoundaryTool(LineTool):
    HELP = "Klikk ut den nye grensen. Høyreklikk der den skal slutte. Esc avslutter"
    REFUSED = "Ingen ny grense"

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("ny-grense", {"linje": line_values(line)})

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("ny-grense", {"linje": line_values(line)})


class PointTool(SurfaceTool):
    """Hvert klikk setter et punkt med klassen som er valgt."""

    HELP = "Klikk i området punktet gjelder. 1 til 9, C og V velger klassen. Esc avslutter"
    REFUSED = "Ikke noe nytt punkt"

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        return point, False

    def add(self, point: QgsPointXY) -> None:
        if not self.new_class:
            self.message.emit("Velg klassen til punktet først, med 1 til 9, C eller V")
            return
        values = [f"{name}={value}" for name, value in self.new_class.items()]
        try:
            result = self._session.run("nytt-punkt", {"sted": line_values([point]), "sett": values})
        except FAILURES as error:
            self.message.emit(f"{self.REFUSED}. {_reason(error)}")
        else:
            self.finished.emit(result)
