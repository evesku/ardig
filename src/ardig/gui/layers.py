"""Kartlag som viser et SOSI-dokument.

Lagene er bare en visning. Dokumentet er fasiten, og etter en endring tegnes
bare objektene som ble påvirket på nytt.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from math import sqrt

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsFeatureRequest,
    QgsGeometry,
    QgsLineString,
    QgsPointXY,
    QgsPolygon,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

from ..rules import Specification, object_value
from ..sosi import Document, SosiError
from ..topology import CURVES, Problem, ring_coordinates, surface_area
from .style import area_label, area_labeling, curve_renderer, remark_symbol, surface_renderer

TYPE_FIELD, AREA_FIELD = 1, 2


class DocumentLayers:
    def __init__(self, document: Document, specification: Specification | None = None):
        self._specification = specification
        self.remarks: dict[int, list[Problem]] = {}
        """Flatene som bryter en regel eller er under en veiledende grense, etter gruppenummer."""
        self._features: dict[int, tuple[QgsVectorLayer, int]] = {}
        self.areas: dict[int, Decimal] = {}
        """Areal i kvadratmeter for hvert gruppenummer som er en hel flate."""
        self._scale = float(document.unit)
        self._origin = tuple(map(float, document.origin))
        self.surfaces = _layer("Flater", "Polygon", document)
        self.curves = _layer("Grenser", "LineString", document)
        self.marked = _layer("Merknader", "Polygon", document)
        self.marked.setRenderer(QgsSingleSymbolRenderer(remark_symbol()))
        self.area_types = {
            object_value(group, "ARTYPE") or "" for group in document.groups if group.name == "FLATE"
        }
        self.surfaces.setRenderer(surface_renderer(self.area_types))
        self.surfaces.setLabeling(area_labeling("areal"))
        self.curves.setRenderer(curve_renderer())
        self._surface_groups: dict[int, int] = {}
        self._marked: dict[int, int] = {}
        self.hidden = 0
        """Antall flater som ikke kan tegnes, for eksempel fordi de har buer."""
        for layer, names in ((self.surfaces, {"FLATE"}), (self.curves, CURVES)):
            indexes = [index for index, group in enumerate(document.groups) if group.name in names]
            self._add(layer, document, indexes)
            layer.dataProvider().createSpatialIndex()
            layer.updateExtents()
        self._mark(document, range(len(document.groups)))

    @property
    def all(self) -> list[QgsVectorLayer]:
        """Alle lagene, øverste først."""
        return [self.marked, self.curves, self.surfaces]

    def _add(self, layer: QgsVectorLayer, document: Document, indexes: list[int]) -> None:
        features, fields = [], layer.fields()
        for index in indexes:
            group = document.groups[index]
            feature = QgsFeature(fields)
            feature.setAttributes([group.serial, object_value(group, "ARTYPE") or "", self._area(document, index)])
            geometry = self._geometry(document, index)
            if geometry is None:
                self.hidden += group.name == "FLATE"
            else:
                feature.setGeometry(geometry)
            features.append(feature)
        ok, added = layer.dataProvider().addFeatures(features)
        if not ok:
            raise RuntimeError("Kartlaget kunne ikke fylles")
        for index, feature in zip(indexes, added):
            self._features[index] = (layer, feature.id())
        self._surface_groups |= {
            feature.id(): index for index, feature in zip(indexes, added) if layer is self.surfaces
        }

    def _remove(self, layer: QgsVectorLayer, indexes: list[int]) -> None:
        features = [self._features.pop(index)[1] for index in indexes]
        layer.dataProvider().deleteFeatures(features)
        for index, feature in zip(indexes, features):
            self._surface_groups.pop(feature, None) if layer is self.surfaces else None
            self.areas.pop(index, None)

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Tegn gruppene med disse numrene på nytt. Noen av dem kan være nye eller fjernet."""
        names = {
            index: document.groups[index].name if index < len(document.groups) else "" for index in groups
        }
        self._mark(document, groups)
        new_types: set[str] = set()
        for layer in (self.surfaces, self.curves):
            changed, values = {}, {}
            kinds = {"FLATE"} if layer is self.surfaces else CURVES
            drawn = [index for index in groups if self._features.get(index, (None,))[0] is layer]
            removed = [index for index in drawn if names[index] not in kinds]
            added = [index for index in groups if index not in self._features and names[index] in kinds]
            if removed:
                self._remove(layer, removed)
            for index in drawn:
                if index in self._features:
                    feature = self._features[index][1]
                    changed[feature] = self._geometry(document, index) or QgsGeometry()
                    kind = object_value(document.groups[index], "ARTYPE") or ""
                    values[feature] = {TYPE_FIELD: kind, AREA_FIELD: self._area(document, index)}
                    new_types |= {kind} - self.area_types if layer is self.surfaces else set()
            if added:
                self._add(layer, document, added)
                if layer is self.surfaces:
                    drawn_types = {object_value(document.groups[index], "ARTYPE") or "" for index in added}
                    new_types |= drawn_types - self.area_types
            if changed or removed or added:
                layer.dataProvider().changeGeometryValues(changed)
                if layer is self.surfaces:
                    layer.dataProvider().changeAttributeValues(values)
                layer.updateExtents()
                layer.triggerRepaint()
        if new_types:
            self.area_types |= new_types
            self.surfaces.setRenderer(surface_renderer(self.area_types))

    def _mark(self, document: Document, groups: Iterable[int]) -> None:
        """Vurder flatene mot spesifikasjonen, og tegn omriss rundt dem som har merknader."""
        if not self._specification:
            return
        provider = self.marked.dataProvider()
        old = {self._marked.pop(index) for index in groups if index in self._marked}
        for index in groups:
            self.remarks.pop(index, None)
        surfaces = [i for i in groups if i < len(document.groups) and document.groups[i].name == "FLATE"]
        for index in surfaces:
            if found := self._specification.check_group(document, document.groups[index]):
                self.remarks[index] = found
        new = [index for index in surfaces if index in self.remarks]
        features = []
        for index in new:
            feature = QgsFeature(self.marked.fields())
            feature.setAttribute(0, document.groups[index].serial)
            feature.setGeometry(self._geometry(document, index) or QgsGeometry())
            features.append(feature)
        if old:
            provider.deleteFeatures(list(old))
        if features:
            _, added = provider.addFeatures(features)
            self._marked |= {index: feature.id() for index, feature in zip(new, added)}
        if old or features:
            self.marked.updateExtents()
            self.marked.triggerRepaint()

    def outline(self, index: int) -> QgsGeometry:
        """Formen til flaten med dette gruppenummeret."""
        layer, feature = self._features[index]
        return layer.getFeature(feature).geometry()

    def surface_at(self, point: QgsPointXY) -> int | None:
        """Gruppenummeret til flaten på dette stedet i kartet."""
        request = QgsFeatureRequest(QgsRectangle(point, point)).setNoAttributes()
        for feature in self.surfaces.getFeatures(request):
            if feature.geometry().contains(point):
                return self._surface_groups[feature.id()]
        return None

    def surface_along(self, line: list[QgsPointXY]) -> int | None:
        """Gruppenummeret til flaten den største delen av linjen ligger i."""
        path = QgsGeometry.fromPolylineXY(line)
        request = QgsFeatureRequest(path.boundingBox()).setNoAttributes()
        inside = {
            self._surface_groups[feature.id()]: feature.geometry().intersection(path).length()
            for feature in self.surfaces.getFeatures(request)
        }
        longest = max(inside, key=inside.__getitem__, default=None)
        return longest if longest is not None and inside[longest] > 0 else None

    def curves_near(self, point: QgsPointXY, reach: float) -> dict[int, QgsGeometry]:
        """Kurvene innenfor avstanden, etter serienummer."""
        area = QgsRectangle(point, point)
        area.grow(reach)
        found = self.curves.getFeatures(QgsFeatureRequest(area))
        curves = {feature["serie"]: feature.geometry() for feature in found}
        return {
            serial: curve
            for serial, curve in curves.items()
            if 0 <= curve.closestSegmentWithContext(point)[0] <= reach**2
        }

    def nearest_boundary(self, point: QgsPointXY, reach: float) -> tuple[QgsPointXY, bool]:
        """Nærmeste punkt på en grense, ellers nærmeste sted på et linjestykke, og om noe ble funnet."""
        vertices, places = [], []
        for curve in self.curves_near(point, reach).values():
            vertex, *_, distance = curve.closestVertex(point)
            vertices.append((distance, vertex))
            distance, place, *_ = curve.closestSegmentWithContext(point)
            places.append((distance, place))
        for found in (vertices, places):
            distance, place = min(found, key=lambda item: item[0], default=(-1, point))
            if distance >= 0 and sqrt(distance) < reach:
                return QgsPointXY(place), True
        return point, False

    def _area(self, document: Document, index: int) -> str:
        """Oppdater arealet til gruppen, og gi teksten som vises i kartet."""
        self.areas.pop(index, None)
        if document.groups[index].name != "FLATE":
            return ""
        try:
            self.areas[index] = surface_area(document, document.groups[index])
        except SosiError:
            return ""
        return area_label(self.areas[index])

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
    layer = QgsVectorLayer(f"{geometry}?field=serie:integer&field=artype:string&field=areal:string", name, "memory")
    layer.setCrs(reference_system(document))
    return layer


def reference_system(document: Document) -> QgsCoordinateReferenceSystem:
    """KOORDSYS 21 til 26 er EUREF89 UTM 31 til 36. Andre vises uten koordinatsystem."""
    values = document.head.values("KOORDSYS")
    if len(values) == 1 and values[0] in {"21", "22", "23", "24", "25", "26"}:
        return QgsCoordinateReferenceSystem(f"EPSG:{25810 + int(values[0])}")
    return QgsCoordinateReferenceSystem()
