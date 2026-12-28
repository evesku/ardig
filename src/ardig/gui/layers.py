"""Kartlag som viser et SOSI-dokument.

Lagene er bare en visning. Dokumentet er fasiten, og etter en endring tegnes
bare objektene som ble påvirket på nytt.
"""

from __future__ import annotations

from collections.abc import Iterable

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsLineString,
    QgsPolygon,
    QgsVectorLayer,
)

from ..rules import object_value
from ..sosi import Document, SosiError
from ..topology import CURVES, ring_coordinates
from .style import curve_renderer, surface_renderer


class DocumentLayers:
    def __init__(self, document: Document):
        self._features: dict[int, tuple[QgsVectorLayer, int]] = {}
        self._scale = float(document.unit)
        self._origin = tuple(map(float, document.origin))
        self.surfaces = _layer("Flater", "Polygon", document)
        self.curves = _layer("Grenser", "LineString", document)
        self.area_types = {
            object_value(group, "ARTYPE") or "" for group in document.groups if group.name == "FLATE"
        }
        self.surfaces.setRenderer(surface_renderer(self.area_types))
        self.curves.setRenderer(curve_renderer())
        self.hidden = 0
        """Antall flater som ikke kan tegnes, for eksempel fordi de har buer."""
        for layer, names in ((self.surfaces, {"FLATE"}), (self.curves, CURVES)):
            self._fill(layer, document, names)

    def _fill(self, layer: QgsVectorLayer, document: Document, names: set[str]) -> None:
        indexes, features = [], []
        for index, group in enumerate(document.groups):
            if group.name not in names:
                continue
            feature = QgsFeature(layer.fields())
            feature.setAttributes([group.serial, object_value(group, "ARTYPE") or ""])
            geometry = self._geometry(document, index)
            if geometry is None:
                self.hidden += group.name == "FLATE"
            else:
                feature.setGeometry(geometry)
            indexes.append(index)
            features.append(feature)
        ok, added = layer.dataProvider().addFeatures(features)
        if not ok:
            raise RuntimeError("Kartlaget kunne ikke fylles")
        for index, feature in zip(indexes, added):
            self._features[index] = (layer, feature.id())
        layer.updateExtents()

    def update(self, document: Document, groups: Iterable[int]) -> None:
        for layer in (self.surfaces, self.curves):
            changed = {}
            for index in groups:
                target, feature = self._features.get(index, (None, 0))
                if target is layer:
                    changed[feature] = self._geometry(document, index) or QgsGeometry()
            if changed:
                layer.dataProvider().changeGeometryValues(changed)
                layer.updateExtents()
                layer.triggerRepaint()

    def _geometry(self, document: Document, index: int) -> QgsGeometry | None:
        group = document.groups[index]
        try:
            if group.name != "FLATE":
                return QgsGeometry(self._line(group.coordinates))
            outer, *holes = (self._line(ring_coordinates(document, ring)) for ring in group.rings)
        except (SosiError, ValueError):
            return None
        polygon = QgsPolygon()
        polygon.setExteriorRing(outer)
        for hole in holes:
            polygon.addInteriorRing(hole)
        return QgsGeometry(polygon)

    def _line(self, coordinates) -> QgsLineString:
        (north, east), scale = self._origin, self._scale
        return QgsLineString(
            [east + e * scale for _, e in coordinates], [north + n * scale for n, _ in coordinates]
        )


def _layer(name: str, geometry: str, document: Document) -> QgsVectorLayer:
    layer = QgsVectorLayer(f"{geometry}?field=serie:integer&field=artype:string", name, "memory")
    layer.setCrs(reference_system(document))
    return layer


def reference_system(document: Document) -> QgsCoordinateReferenceSystem:
    """KOORDSYS 21 til 26 er EUREF89 UTM 31 til 36. Andre vises uten koordinatsystem."""
    values = document.head.values("KOORDSYS")
    if len(values) == 1 and values[0] in {"21", "22", "23", "24", "25", "26"}:
        return QgsCoordinateReferenceSystem(f"EPSG:{25810 + int(values[0])}")
    return QgsCoordinateReferenceSystem()
