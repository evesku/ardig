"""Hindrer at kartet blir stående med et gammelt bilde av et lag.

QGIS husker bildet av hvert lag, og glemmer det når laget endres. Er en tegning i
gang akkurat da, kan den bli ferdig etterpå og legge det gamle bildet tilbake. Da
blir laget tegnet en gang til når kartet er ferdig.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from functools import partial

from qgis.core import QgsMapLayer
from qgis.gui import QgsMapCanvas

ABORTED = 2.0
"""Sekunder en avbrutt tegning kan bruke på å bli ferdig."""


class Redrawing:
    def __init__(self, canvas: QgsMapCanvas):
        self._canvas = canvas
        self._late: dict[str, QgsMapLayer] = {}
        self._aborted = float("-inf")
        self._repeating = False
        """Om lagene tegnes om herfra. Ellers ville de blitt tegnet om og om igjen."""
        canvas.mapRefreshCanceled.connect(self._abort)
        canvas.mapCanvasRefreshed.connect(self._finish)

    def follow(self, layers: Iterable[QgsMapLayer]) -> None:
        for layer in layers:
            layer.repaintRequested.connect(partial(self._changed, layer.id(), layer))

    def forget(self) -> None:
        """Lagene skal fjernes."""
        self._late.clear()

    def _abort(self) -> None:
        self._aborted = time.monotonic()

    def _changed(self, key: str, layer: QgsMapLayer, *_args) -> None:
        if self._repeating:
            return
        if self._canvas.isDrawing() or time.monotonic() - self._aborted < ABORTED:
            self._late[key] = layer

    def _finish(self) -> None:
        late, self._late = self._late, {}
        # Den avbrutte tegningen kan være i gang ennå, selv om en nyere er ferdig. Tiden må derfor løpe ut.
        self._repeating = True
        try:
            for layer in late.values():
                layer.triggerRepaint()
        finally:
            self._repeating = False
