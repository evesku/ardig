"""De godkjente objektene i arbeidslisten, merket i kartet."""

from __future__ import annotations

from collections.abc import Iterable

from qgis.core import (
    QgsFeature,
    QgsFillSymbol,
    QgsFontMarkerSymbolLayer,
    QgsGeometry,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QPointF
from qgis.PyQt.QtGui import QColor

from ...session import Session
from ..view.layers import reference_system

COLOR = "#067a3b"


def _surface() -> QgsFillSymbol:
    """Tynn skravur uten omriss, så flybildet synes og grensene ser ut som før."""
    hatch = QgsLinePatternFillSymbolLayer()
    hatch.setLineAngle(45)
    hatch.setDistance(2.6)
    hatch.setSubSymbol(QgsLineSymbol.createSimple({"color": "6,122,59,170", "width": "0.3"}))
    symbol = QgsFillSymbol()
    symbol.changeSymbolLayer(0, hatch)
    return symbol


def _point() -> QgsMarkerSymbol:
    """En hake ved siden av punktet, med hvit kant så den synes på flybildet."""
    mark = QgsFontMarkerSymbolLayer("Sans Serif", "✓", 6, QColor(COLOR))
    mark.setStrokeColor(QColor("white"))
    mark.setStrokeWidth(0.35)
    mark.setOffset(QPointF(3.5, -3))
    symbol = QgsMarkerSymbol()
    symbol.changeSymbolLayer(0, mark)
    return symbol


class ApprovedLayers:
    """Lagene er tomme, og tegnes ikke, før noe er godkjent."""

    def __init__(self, session: Session):
        self._parts: dict[str, QgsVectorLayer] = {}
        for geometry, symbol in (
            ("Point", _point()),
            ("LineString", QgsLineSymbol.createSimple({"color": COLOR, "width": "1.6", "capstyle": "round"})),
            ("Polygon", _surface()),
        ):
            layer = QgsVectorLayer(geometry, "Godkjent", "memory")
            layer.setCrs(reference_system(session.document))
            layer.setRenderer(QgsSingleSymbolRenderer(symbol))
            self._parts[geometry] = layer

    @property
    def shown(self) -> list[QgsVectorLayer]:
        return [layer for layer in self._parts.values() if layer.featureCount()]

    def fill(self, shapes: Iterable[tuple[str, QgsGeometry]]) -> None:
        """Merk disse formene. Hver har slaget til objektet: ``flater``, ``grenser`` eller ``punkter``."""
        found: dict[str, list[QgsFeature]] = {name: [] for name in self._parts}
        names = {"flater": "Polygon", "grenser": "LineString"}
        for kind, geometry in shapes:
            feature = QgsFeature()
            feature.setGeometry(geometry)
            found[names.get(kind, "Point")].append(feature)
        for name, layer in self._parts.items():
            layer.dataProvider().truncate()
            layer.dataProvider().addFeatures(found[name])
            layer.updateExtents()
            layer.triggerRepaint()
