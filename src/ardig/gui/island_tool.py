"""Tegn en ny flate inni en annen, med kontroll og arealer mens den tegnes."""

from __future__ import annotations

from qgis.core import QgsPointXY

from ..evaluation import ToolRun
from ..extensions import ToolResult
from .line_tool import SurfaceTool, line_values


class IslandTool(SurfaceTool):
    """Det første klikket avgjør hvilken flate den nye ligger i."""

    HELP = "Klikk rundt den nye flaten, inne i en flate som finnes. Høyreklikk lager den. Esc avslutter"
    REFUSED = "Ingen ny flate"

    def add(self, point: QgsPointXY) -> None:
        if not self._points:
            index = self._layers.surface_at(point)
            if index is None:
                self.message.emit("Begynn inne i en flate")
                return
            self.surface = index
            self.message.emit("Klikk ut hjørnene. Linjen lukkes av seg selv")
        super().add(point)

    def snap(self, point: QgsPointXY) -> tuple[QgsPointXY, bool]:
        """Linjen festes ikke, for den skal ikke berøre andre grenser."""
        return point, False

    def shape(self, line: list[QgsPointXY]) -> list[QgsPointXY]:
        return [*line, line[0]] if len(line) > 2 else line

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("ny-flate", self._values(line))

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("ny-flate", self._values(line))

    def _values(self, line: list[QgsPointXY]) -> dict:
        serial = self._session.document.groups[self.surface].serial
        return {"i": serial, "linje": line_values(line), "klasse": self.new_class}
