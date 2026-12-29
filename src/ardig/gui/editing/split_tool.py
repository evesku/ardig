"""Tegn en linje over en flate for å dele den, med arealene mens linjen tegnes."""

from __future__ import annotations

from qgis.core import QgsPointXY

from ...evaluation import ToolRun
from ...extensions import ToolResult
from ...sosi import SosiError
from .line_tool import SurfaceTool, line_values


class SplitTool(SurfaceTool):
    """Linjen avgjør hvilken flate som deles: den som har mest av linjen."""

    HELP = "Tegn en linje over flaten, fra grense til grense. Høyreklikk der den skal slutte. Esc avslutter"
    REFUSED = "Ikke delt"

    def sketch(self, line: list[QgsPointXY]) -> ToolResult:
        return self._session.sketch("del", self._values(line))

    def run(self, line: list[QgsPointXY]) -> ToolRun:
        return self._session.run("del", self._values(line))

    def _values(self, line: list[QgsPointXY]) -> dict:
        found = self._layers.surface_along(line) if len(line) > 1 else None
        if found is None:
            raise SosiError("Linjen går ikke over en flate")
        self.surface = found
        serial = self._session.document.groups[found].serial
        return {"flate": serial, "linje": line_values(line), "klasse": self.new_class}
