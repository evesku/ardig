"""Kartlag med påvisningene fra en kontroll: sirkler, streker, tekster og fargede flater."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

from ... import fysak
from ...sosi import Document, SosiError
from ...topology import CURVES
from .style import area_text, control_renderer, note_labeling

TEXT = "tekst"
"""Stilen til et sted som bare har tekst."""


class ControlLayers:
    def __init__(
        self,
        make_layer: Callable[[str, str, Iterable[str]], QgsVectorLayer],
        shape: Callable[[Document, int], QgsGeometry | None],
        areas: Mapping[int, Decimal],
    ):
        self._shape, self._areas = shape, areas
        self.marks = make_layer("Kontroll", "Point", ("stil", *fysak.CONTROL_NOTES))
        self.fills = make_layer("Kontrollflater", "Polygon", ("stil",))
        self.marks.setLabeling(note_labeling(fysak.CONTROL_NOTES))
        self.marks.setLabelsEnabled(True)
        # Ellers får steder som bare har tekst en tilfeldig prikk fra QGIS.
        self.marks.setRenderer(control_renderer({}, TEXT))
        self._used: dict[str, fysak.Mark] = {}
        self._features: dict[int, list[tuple[QgsVectorLayer, int]]] = {}

    @property
    def used(self) -> list[fysak.Mark]:
        """Det som står i kartet nå, til tegnforklaringen."""
        shown = {
            feature["stil"] for layer in (self.marks, self.fills) for feature in layer.getFeatures()
        }
        return [mark for key, mark in self._used.items() if key in shown]

    def update(self, document: Document, groups: Iterable[int]) -> None:
        """Tegn gruppene med disse numrene på nytt."""
        known, touched = len(self._used), False
        new: dict[QgsVectorLayer, list[tuple[int, QgsFeature]]] = {self.marks: [], self.fills: []}
        for index in groups:
            for layer, feature in self._features.pop(index, ()):
                layer.dataProvider().deleteFeatures([feature])
                touched = True
            if index < len(document.groups):
                for layer, feature in self._found(document, index):
                    new[layer].append((index, feature))
        for layer, found in new.items():
            if found:
                _, added = layer.dataProvider().addFeatures([feature for _, feature in found])
                for (index, _), feature in zip(found, added):
                    self._features.setdefault(index, []).append((layer, feature.id()))
                touched = True
        if len(self._used) > known:
            for layer in (self.marks, self.fills):
                layer.setRenderer(control_renderer(self._used, TEXT))
        if touched:
            for layer in (self.marks, self.fills):
                layer.updateExtents()
                layer.triggerRepaint()

    def _found(self, document: Document, index: int) -> Iterable[tuple[QgsVectorLayer, QgsFeature]]:
        group = document.groups[index]
        try:
            if group.name in CURVES:
                for ne, mark in fysak.node_marks(group):
                    yield self.marks, self._feature(self.marks, _point(document, ne), mark)
            elif group.name in ("PUNKT", "FLATE") and group.coordinates:
                area = self._areas.get(index)
                found = fysak.controls(
                    group, None if area is None else float(area), "" if area is None else area_text(area)
                )
                place = _point(document, group.coordinates[0]) if found.marks or found.notes else None
                for mark in found.marks:
                    yield self.marks, self._feature(self.marks, place, mark)
                if found.notes:
                    feature = self._feature(self.marks, place)
                    for name, text in found.notes:
                        feature[name] = text
                    yield self.marks, feature
                if group.name == "FLATE" and found.fills and (shape := self._shape(document, index)):
                    for mark in found.fills:
                        yield self.fills, self._feature(self.fills, shape, mark)
        except SosiError:
            return  # Objektet har en geometri ARDig ikke tegner.

    def _feature(self, layer: QgsVectorLayer, geometry: QgsGeometry, mark: fysak.Mark | None = None) -> QgsFeature:
        feature = QgsFeature(layer.fields())
        feature.setGeometry(geometry)
        key = TEXT
        if mark:
            key = f"{mark.name} {mark.text}".strip()
            self._used.setdefault(key, mark)
        feature["stil"] = key
        return feature


def _point(document: Document, ne: tuple[int, int]) -> QgsGeometry:
    north, east = document.to_world(ne)
    return QgsGeometry.fromPointXY(QgsPointXY(float(east), float(north)))
