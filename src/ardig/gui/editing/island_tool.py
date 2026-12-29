"""Tegn en ny flate over dem som finnes, med kontroll og arealer mens den tegnes."""

from __future__ import annotations

from qgis.core import QgsPointXY

from ...evaluation import ToolRun
from ...extensions import ToolResult
from .line_tool import SurfaceTool, line_values


class IslandTool(SurfaceTool):
    """Linjen lukkes av seg selv, og kan gå over flere flater."""

    HELP = "Klikk rundt den nye flaten. Den kan gå over flere flater. Høyreklikk lager den. Esc avslutter"
    REFUSED = "Ingen ny flate"

    def shape(self, line: list[QgsPointXY]) -> list[QgsPointXY]:
        return [*line, line[0]] if len(line) > 2 else line

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("ny-flate", self._values(line))

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("ny-flate", self._values(line))

    def _values(self, line: list[QgsPointXY]) -> dict:
        return {"linje": line_values(line), "klasse": self.new_class}
