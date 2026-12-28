"""Tegn en ny flate inni en annen, med kontroll og arealer mens den tegnes."""

from __future__ import annotations

from qgis.core import QgsPointXY
from qgis.gui import QgsMapCanvas

from ..evaluation import ToolRun
from ..extensions import ToolResult
from ..session import Session
from .layers import DocumentLayers
from .line_tool import LineTool, line_values
from .vertices import VertexFinder


class IslandTool(LineTool):
    """Det første klikket avgjør hvilken flate den nye ligger i."""

    HELP = "Klikk rundt den nye flaten, inne i en flate som finnes. Esc avslutter"
    REFUSED = "Ingen ny flate"

    def __init__(
        self, canvas: QgsMapCanvas, session: Session, finder: VertexFinder, layers: DocumentLayers
    ):
        super().__init__(canvas, session, finder)
        self._layers = layers
        self.around = 0
        """Gruppenummeret til flaten rundt."""

    def add(self, point: QgsPointXY) -> None:
        if not self._points:
            index = self._layers.surface_at(point)
            if index is None:
                self.message.emit("Begynn inne i en flate")
                return
            self.around = index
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
        serial = self._session.document.groups[self.around].serial
        return {"i": serial, "linje": line_values(line)}
