"""Kartlaget med knutepunktene: stedene der to eller flere grenseender møtes."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsMarkerSymbol,
    QgsNullSymbolRenderer,
    QgsPointXY,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

from ...sosi import Document
from ...topology import CURVES, LEGAL_END
from .style import VERTEX_SCALE


class NodeLayer:
    """Prikkene tegnes over punktene på grensene, og bare når de vises."""

    def __init__(self, layer: QgsVectorLayer):
        self.layer = layer
        layer.setMinimumScale(VERTEX_SCALE)
        layer.setScaleBasedVisibility(True)
        self._ends: dict[int, tuple[tuple[int, int], ...]] = {}
        """Endene til hver grense, etter gruppenummer. En lovlig løs ende er ikke med."""
        self._count: Counter = Counter()
        self._features: dict[tuple[int, int], int] = {}
        self.show(True)

    def show(self, on: bool) -> None:
        if on:
            dot = QgsMarkerSymbol.createSimple(
                {"name": "circle", "color": "40,40,40", "outline_color": "255,255,255", "size": "2.4"}
            )
            self.layer.setRenderer(QgsSingleSymbolRenderer(dot))
        else:
            self.layer.setRenderer(QgsNullSymbolRenderer())
        self.layer.triggerRepaint()

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Les endene til gruppene med disse numrene på nytt."""
        touched = set()
        for index in groups:
            old = self._ends.pop(index, ())
            self._count.subtract(old)
            new = _ends(document, index)
            if new:
                self._ends[index] = new
                self._count.update(new)
            touched.update(old, new)
        gone = [self._features.pop(ne) for ne in touched if self._count[ne] < 2 and ne in self._features]
        added = [ne for ne in touched if self._count[ne] > 1 and ne not in self._features]
        if gone:
            self.layer.dataProvider().deleteFeatures(gone)
        if added:
            features = []
            for ne in added:
                north, east = document.to_world(ne)
                feature = QgsFeature(self.layer.fields())
                feature.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(east), float(north))))
                features.append(feature)
            _, made = self.layer.dataProvider().addFeatures(features)
            self._features.update((ne, feature.id()) for ne, feature in zip(added, made))
        if gone or added:
            self.layer.updateExtents()
            self.layer.triggerRepaint()


def _ends(document: Document, index: int) -> tuple[tuple[int, int], ...]:
    group = document.groups[index] if index < len(document.groups) else None
    if group is None or group.name not in CURVES or len(group.points) < 2:
        return ()
    return tuple(group.coordinates[end] for end in (0, -1) if group.points[end].kp != LEGAL_END)
