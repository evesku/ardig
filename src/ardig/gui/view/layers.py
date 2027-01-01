"""Kartlag som viser et SOSI-dokument.

Lagene er bare en visning. Dokumentet er fasiten, og etter en endring tegnes
bare objektene som ble påvirket på nytt.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from functools import partial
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

from ... import fysak
from ...rules import Specification, object_value
from ...sosi import Document, SosiError
from ...topology import CURVES, Problem, is_area_point, is_point, ring_coordinates, same_outline, surface_area
from .control_layers import ControlLayers
from .signatures import (
    LINE_FIELDS,
    PLACE_FIELDS,
    POINT_FIELDS,
    SIGN_FIELDS,
    TEXT_FIELDS,
    CenterSigns,
    CurveTexts,
    OtherPoints,
    PointSigns,
    SurfaceTexts,
    note_text,
    sign_key,
    written,
)
from .node_layer import NodeLayer
from .style import (
    PLAIN,
    Shown,
    area_label,
    area_labeling,
    curve_renderer,
    load_sign_font,
    note_labeling,
    plain_renderer,
    point_renderer,
    remark_symbol,
    sign_places,
    surface_renderer,
)

FIELDS = ("artype", "areal", "stil", *fysak.NOTES)
TYPE_FIELD, AREA_FIELD, STYLE_FIELD, FIRST_NOTE = 1, 2, 3, 4
SIGN_ROOM = 2.5
"""Hvor langt fra midten av et tegn et klikk treffer punktet, i millimeter."""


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
        self.surfaces = _layer("Flater", "Polygon", (*FIELDS, *PLACE_FIELDS), document=document)
        self.curves = _layer("Grenser", "LineString", document=document)
        self.points = _layer("Punkt uten flate", "Point", document=document)
        self.marked = _layer("Merknader", "Polygon", document=document)
        self.marked.setRenderer(QgsSingleSymbolRenderer(remark_symbol()))
        self.area_types = {
            object_value(group, "ARTYPE") or "" for group in document.groups if group.name == "FLATE"
        }
        self.surfaces.setRenderer(surface_renderer(self.area_types))
        self.surfaces.setLabeling(area_labeling("areal", Shown()))
        self._show_vertices = True
        self.plain = False
        """Om bare grensene vises, som svarte streker. Resten kan fortsatt velges og endres."""
        self.unformed = False
        """Om kartet vises som om flatene ikke er dannet. Dataene er de samme."""
        self.signs_shown = False
        """Om signaturene står midt i flatene."""
        self.areas_shown = self.texts_shown = True
        self._strokes: dict[str, tuple[fysak.Stroke, ...]] = {}
        self._signs: dict[str, tuple[fysak.Sign, ...]] = {}
        load_sign_font()
        self.points.setLabeling(note_labeling())
        self.points.setLabelsEnabled(True)
        self._surface_groups: dict[int, int] = {}
        self._point_groups: dict[int, int] = {}
        self._marked: dict[int, int] = {}
        self.hidden = 0
        """Antall flater som ikke kan tegnes, for eksempel fordi de har buer."""
        kinds = [self._layer_of(document, index) for index in range(len(document.groups))]
        for layer in (self.surfaces, self.curves, self.points):
            indexes = [index for index, kind in enumerate(kinds) if kind is layer]
            self._add(layer, document, indexes)
            layer.dataProvider().createSpatialIndex()
            layer.updateExtents()
        self.fysak = self._like_fysak
        """Om grensene har strekene fra FYSAK. Det har de når de fleste flatene ikke er dannet, eller vises slik."""
        self._style_curves()
        self._style_points()
        self.controls = ControlLayers(partial(_layer, document=document), self._geometry, self.areas)
        count, make = len(document.groups), partial(_layer, document=document)
        self.nodes = NodeLayer(make("Knutepunkt", "Point", ()))
        self.nodes.update(document, range(count))
        self.signs = CenterSigns(make("Signaturer", "Point", SIGN_FIELDS), count, self._geometry, self._area_label)
        self.places = PointSigns(
            make("Signaturer uten flater", "Point", POINT_FIELDS), count, self._geometry, self._area_label
        )
        texts = make("Fritekster", "Point", TEXT_FIELDS), make("Fritekster uten flater", "Point", TEXT_FIELDS)
        self.texts = SurfaceTexts(texts[0], count, self._geometry, self._area_label, False)
        self.place_texts = SurfaceTexts(texts[1], count, self._geometry, self._area_label, True)
        self.curve_texts = CurveTexts(make("Fritekster på grenser", "Point", LINE_FIELDS), count, self._geometry)
        self.others = OtherPoints(make("Andre punkt", "Point", LINE_FIELDS), count)
        self._document = document
        everything = range(count)
        self._mark(document, everything)
        self.controls.update(document, everything)

    def _layer_of(self, document: Document, index: int) -> QgsVectorLayer | None:
        """Laget gruppen hører til i."""
        group = document.groups[index] if index < len(document.groups) else None
        if group is None:
            return None
        if group.name == "FLATE":
            return self.surfaces
        if group.name in CURVES:
            return self.curves
        return self.points if is_area_point(group) else None

    @property
    def _without_surfaces(self) -> bool:
        return self.points.featureCount() > self.surfaces.featureCount() or not self.surfaces.featureCount()

    @property
    def _like_fysak(self) -> bool:
        return self.unformed or self._without_surfaces

    def _style_curves(self) -> None:
        if self.plain:
            self.curves.setRenderer(plain_renderer())
        else:
            self.curves.setRenderer(curve_renderer(self._show_vertices, self._strokes if self.fysak else None))

    def _style_points(self) -> None:
        self.points.setRenderer(point_renderer(self._signs))

    def show_vertices(self, on: bool) -> None:
        self._show_vertices = on
        self.nodes.show(on)
        self._style_curves()
        self.curves.triggerRepaint()

    def show_plain(self, on: bool) -> None:
        self.plain = on
        self._style_curves()
        self.curves.triggerRepaint()

    @property
    def strokes(self) -> list[fysak.Stroke]:
        """Strekene grensene er tegnet med, når det er etter reglene i FYSAK eller bare grensene vises."""
        if self.plain:
            return [PLAIN]
        used = {stroke for strokes in self._strokes.values() for stroke in strokes} if self.fysak else set()
        return [stroke for stroke in fysak.STROKES if stroke in used]

    def show_unformed(self, on: bool) -> None:
        """Vis grensene og signaturene som i FYSAK i stedet for flatene, eller flatene igjen."""
        self.unformed, self.fysak = on, on or self._without_surfaces
        self._style_curves()
        self.curves.triggerRepaint()
        self._show_signs()

    def show_signs(self, on: bool) -> None:
        """Vis signaturene midt i flatene."""
        self.signs_shown = on
        self._show_signs()

    def show_areas(self, on: bool) -> None:
        """Vis arealtallene."""
        self.areas_shown = on
        self.surfaces.setLabelsEnabled(on)
        self._show_signs()

    def show_texts(self, on: bool) -> None:
        """Vis fritekstene."""
        if on != self.texts_shown:
            self.texts_shown = on
            notes = {name: note for name, note in fysak.NOTES.items() if on or name != "streng"}
            self.points.setLabeling(note_labeling(notes))
            self.points.triggerRepaint()
            self._show_signs()

    def _show_signs(self) -> None:
        shown = Shown(self.signs_shown, self.areas_shown, self.texts_shown)
        formed, texts = not self.unformed, self.texts_shown
        for layer, on in (
            (self.signs, formed and shown.signs),
            (self.texts, formed and texts),
            (self.places, self.unformed),
            (self.place_texts, self.unformed and texts),
            (self.curve_texts, texts),
            (self.others, True),
        ):
            layer.show(on, self._document)
        self.others.show_with(texts)
        for layer in (self.signs, self.texts, self.places):
            layer.show_with(shown)
        self._place_areas()
        self.surfaces.setLabeling(area_labeling("areal", shown))
        self.surfaces.triggerRepaint()

    def _area_label(self, index: int) -> str:
        return area_label(self.areas[index]) if index in self.areas else ""

    def _place_areas(self) -> None:
        """Gi flatene stedene signaturene deres har fått."""
        moved, self.signs.moved = self.signs.moved, {}
        if moved:
            first = 1 + len(FIELDS)
            # En gruppe som skifter fra grense til flate, blir først lagt til når ``update`` kalles en gang til.
            drawn = {index: place for index, place in moved.items() if index in self._features}
            values = {self._features[index][1]: dict(enumerate(place, first)) for index, place in drawn.items()}
            self.surfaces.dataProvider().changeAttributeValues(values)
            self.surfaces.triggerRepaint()

    @property
    def all(self) -> list[QgsVectorLayer]:
        """Alle lagene, øverste først."""
        texts = [self.others.layer, self.curve_texts.layer, self.place_texts.layer, self.texts.layer]
        lines = [self.marked, self.controls.marks, *texts, self.points, self.places.layer, self.signs.layer, self.nodes.layer, self.curves]
        return [*lines, self.controls.fills, self.surfaces]

    def visible(self, remarks: bool) -> list[QgsVectorLayer]:
        """Lagene som skal vises nå, øverste først. ``remarks`` er merknadene og påvisningene."""
        if self.plain:
            return [self.curves]
        formed = {self.surfaces, self.controls.fills, self.marked, self.signs.layer, self.texts.layer}
        hidden = formed if self.unformed else {self.places.layer, self.place_texts.layer}
        if not remarks:
            hidden = hidden | {self.marked, self.controls.marks, self.controls.fills}
        if not self.texts_shown:
            hidden = hidden | {self.texts.layer, self.place_texts.layer, self.curve_texts.layer}
        if not self.signs_shown:
            hidden = hidden | {self.signs.layer}
        return [layer for layer in self.all if layer not in hidden]

    def _add(self, layer: QgsVectorLayer, document: Document, indexes: list[int]) -> None:
        features, fields = [], layer.fields()
        for index in indexes:
            group = document.groups[index]
            feature = QgsFeature(fields)
            values = [group.serial, *self._attributes(document, index).values()]
            feature.setAttributes(values + [None] * (fields.count() - len(values)))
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
        groups = {self.surfaces.id(): self._surface_groups, self.points.id(): self._point_groups}.get(layer.id())
        if groups is not None:
            groups |= {feature.id(): index for index, feature in zip(indexes, added)}

    def _attributes(self, document: Document, index: int) -> dict[int, str]:
        """Verdiene i feltene etter serienummeret."""
        group = document.groups[index]
        style, notes = "", {}
        if group.name in CURVES:
            strokes = fysak.curve_strokes(group)
            style = " ".join(str(fysak.STROKES.index(stroke)) for stroke in strokes)
            self._strokes.setdefault(style, strokes)
        elif group.name != "FLATE":
            signs, notes = fysak.point_signs(group), fysak.point_notes(group)
            notes |= {"streng": note_text(written(group)), "informasjon": ""}
            style = sign_key(signs)
            self._signs.setdefault(style, signs)
        kind = object_value(group, "ARTYPE") or ""
        values = {TYPE_FIELD: kind, AREA_FIELD: self._area(document, index), STYLE_FIELD: style}
        return values | {FIRST_NOTE + i: notes.get(name, "") for i, name in enumerate(fysak.NOTES)}

    def _remove(self, layer: QgsVectorLayer, indexes: list[int]) -> None:
        features = [self._features.pop(index)[1] for index in indexes]
        layer.dataProvider().deleteFeatures(features)
        for index, feature in zip(indexes, features):
            if layer is not self.curves:
                (self._surface_groups if layer is self.surfaces else self._point_groups).pop(feature, None)
            self.areas.pop(index, None)

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Tegn gruppene med disse numrene på nytt. Noen av dem kan være nye eller fjernet."""
        self._mark(document, groups)  # Merknadene avhenger av naboene også.
        groups = [index for index in groups if self._looks_new(document, index)]
        kinds = {index: self._layer_of(document, index) for index in groups}
        new_types: set[str] = set()
        known = len(self._strokes), len(self._signs)
        for layer in (self.surfaces, self.curves, self.points):
            changed, values = {}, {}
            drawn = [index for index in groups if self._features.get(index, (None,))[0] is layer]
            removed = [index for index in drawn if kinds[index] is not layer]
            added = [index for index in groups if index not in self._features and kinds[index] is layer]
            if removed:
                self._remove(layer, removed)
            for index in drawn:
                if index in self._features:
                    feature = self._features[index][1]
                    changed[feature] = self._geometry(document, index) or QgsGeometry()
                    values[feature] = self._attributes(document, index)
                    new_types |= {values[feature][TYPE_FIELD]} - self.area_types if layer is self.surfaces else set()
            if added:
                self._add(layer, document, added)
                if layer is self.surfaces:
                    drawn_types = {object_value(document.groups[index], "ARTYPE") or "" for index in added}
                    new_types |= drawn_types - self.area_types
            if changed or removed or added:
                layer.dataProvider().changeGeometryValues(changed)
                layer.dataProvider().changeAttributeValues(values)
                layer.updateExtents()
                layer.triggerRepaint()
        if new_types:
            self.area_types |= new_types
            self.surfaces.setRenderer(surface_renderer(self.area_types))
        if self.fysak != self._like_fysak or self.fysak and len(self._strokes) > known[0]:
            self.fysak = self._like_fysak
            self._style_curves()
            self.curves.triggerRepaint()
        if len(self._signs) > known[1]:
            self._style_points()
        self.controls.update(document, groups)
        self.nodes.update(document, groups)
        self._document = document
        for layer in (self.signs, self.places, self.texts, self.place_texts, self.curve_texts, self.others):
            layer.update(document, groups)
        self._place_areas()

    def _looks_new(self, document: Document, index: int) -> bool:
        """Om gruppen må tegnes på nytt. En nabo til en flate som er endret, ser ofte ut som før."""
        old = self._document
        if index >= min(len(old.groups), len(document.groups)) or old.groups[index] is not document.groups[index]:
            return True
        if self._features.get(index, (None,))[0] is not self._layer_of(document, index):
            return True
        return document.groups[index].name == "FLATE" and not same_outline(old, document, index)

    def _mark(self, document: Document, groups: Iterable[int]) -> None:
        """Vurder flatene mot spesifikasjonen, og tegn omriss rundt dem som har merknader."""
        if not self._specification:
            return
        provider = self.marked.dataProvider()
        old = {self._marked.pop(index) for index in groups if index in self._marked}
        for index in groups:
            self.remarks.pop(index, None)
        surfaces = [i for i in groups if self._layer_of(document, i) in (self.surfaces, self.points)]
        for index in surfaces:
            if found := self._specification.check_group(document, document.groups[index]):
                self.remarks[index] = found
        new = [i for i in surfaces if i in self.remarks and document.groups[i].name == "FLATE"]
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
        """Formen til objektet med dette gruppenummeret."""
        if index not in self._features:  # Et punkt uten arealtype
            return self._geometry(self._document, index) or QgsGeometry()
        layer, feature = self._features[index]
        return layer.getFeature(feature).geometry()

    def surface_at(self, point: QgsPointXY) -> int | None:
        """Gruppenummeret til flaten på dette stedet i kartet."""
        request = QgsFeatureRequest(QgsRectangle(point, point)).setNoAttributes()
        for feature in self.surfaces.getFeatures(request):
            if feature.geometry().contains(point):
                return self._surface_groups[feature.id()]
        return None

    def area_point_at(self, place: QgsPointXY, millimetre: float) -> int | None:
        """Gruppenummeret til punktet med signaturen på dette stedet. ``millimetre`` er lengden i kartet."""
        room = SIGN_ROOM * millimetre
        area = QgsRectangle(place, place)
        area.grow(room)
        area.setXMinimum(area.xMinimum() - 20 * millimetre)
        best, found = room, None
        for feature in self.points.getFeatures(QgsFeatureRequest(area)):
            point = feature.geometry().asPoint()
            for right in sign_places(self._signs[feature["stil"]]) or [0.0]:
                distance = place.distance(point.x() + right * millimetre, point.y())
                if distance < best:
                    best, found = distance, self._point_groups[feature.id()]
        return found

    def other_point_at(self, place: QgsPointXY, millimetre: float) -> int | None:
        """Gruppenummeret til punktet uten arealtype på dette stedet."""
        return self.others.at(place, SIGN_ROOM * millimetre)

    def area_point_near(self, place: QgsPointXY, reach: float) -> int | None:
        """Gruppenummeret til punktet som er nærmest stedet, innenfor avstanden."""
        area = QgsRectangle(place, place)
        area.grow(reach)
        near = {
            self._point_groups[feature.id()]: feature.geometry().asPoint().distance(place)
            for feature in self.points.getFeatures(QgsFeatureRequest(area))
        }
        return min(near, key=near.__getitem__, default=None)

    def objects_within(self, area: QgsGeometry) -> tuple[list[int], list[int]]:
        """Det som overlapper området: gruppenumrene til flatene og punktene, og serienumrene til grensene.

        Med «Bare grenser» er det bare grensene som vises, og da er det bare de som er med.
        """
        if not area.isGeosValid():  # et polygon som krysser seg selv
            area = area.makeValid()
        engine = QgsGeometry.createGeometryEngine(area.constGet())
        engine.prepareGeometry()
        request = QgsFeatureRequest(area.boundingBox())

        def inside(layer):
            return (f for f in layer.getFeatures(request) if engine.intersects(f.geometry().constGet()))

        found: set[int] = set()
        if not self.plain:
            found.update(self._surface_groups[feature.id()] for feature in inside(self.surfaces))
            found.update(self._point_groups[feature.id()] for feature in inside(self.points))
            found.update(feature["gruppe"] for feature in inside(self.others.layer))
        return sorted(found), sorted({feature["serie"] for feature in inside(self.curves)})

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

    def boundary_distance(self, point: QgsPointXY, reach: float) -> float | None:
        """Avstanden til nærmeste grense, eller None når det ikke er noen innenfor ``reach``."""
        curves = self.curves_near(point, reach).values()
        return min((sqrt(curve.closestSegmentWithContext(point)[0]) for curve in curves), default=None)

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
            if is_point(group):
                north, east = document.to_world(group.coordinates[0])
                return QgsGeometry.fromPointXY(QgsPointXY(float(east), float(north)))
            if group.name != "FLATE":
                return QgsGeometry(self._line(group.coordinates))
            outer, *holes = (self._line(ring_coordinates(document, ring)) for ring in group.rings)
        except (SosiError, ValueError, IndexError):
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


def _layer(
    name: str, geometry: str, names: Iterable[str] = FIELDS, *, document: Document
) -> QgsVectorLayer:
    # Tekster med informasjon og farger blir lett lengre enn de 255 tegnene et felt ellers rommer.
    fields = "".join(f"&field={field if ':' in field else f'{field}:string(0)'}" for field in names)
    layer = QgsVectorLayer(f"{geometry}?field=serie:integer{fields}", name, "memory")
    layer.setCrs(reference_system(document))
    return layer


def reference_system(document: Document) -> QgsCoordinateReferenceSystem:
    """KOORDSYS 21 til 26 er EUREF89 UTM 31 til 36. Andre vises uten koordinatsystem."""
    values = document.head.values("KOORDSYS")
    if len(values) == 1 and values[0] in {"21", "22", "23", "24", "25", "26"}:
        return QgsCoordinateReferenceSystem(f"EPSG:{25810 + int(values[0])}")
    return QgsCoordinateReferenceSystem()
