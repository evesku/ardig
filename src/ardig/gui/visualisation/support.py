"""Støttelag fra filer: les dem inn, gi dem en stil, og finn hva de sier på et sted i kartet."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from html import escape
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeature,
    QgsFeatureRequest,
    QgsFeatureSource,
    QgsFillSymbol,
    QgsGeometry,
    QgsLineString,
    QgsLineSymbol,
    QgsMapLayer,
    QgsMarkerSymbol,
    QgsPalettedRasterRenderer,
    QgsPointXY,
    QgsPolygon,
    QgsProject,
    QgsRaster,
    QgsRasterLayer,
    QgsRectangle,
    QgsSingleSymbolRenderer,
    QgsSpatialIndex,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QPoint, QStandardPaths, Qt
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import QFrame, QLabel, QVBoxLayout

from ...properties import group_values
from ...rules import coded
from ...sosi import Document, SosiError
from ...topology import CURVES, ring_coordinates
from ..view.layers import reference_system

FILTER = (
    "Kartdata (*.gpkg *.shp *.geojson *.json *.gml *.kml *.gdb *.fgb *.tab *.sqlite *.sos *.SOS *.tif *.tiff *.vrt *.asc *.jp2);;"
    "Alle filer (*)"
)
COLORS = ("#d1006c", "#5b2bd6", "#0068c9", "#c24a00", "#00796b", "#7a5c00")
"""Farger som skiller seg fra arealtypene. Lagene får dem etter tur."""
ROOM = 15
"""Piksler mellom boksen og kanten av kartet."""
LONGEST = 32
"""Antall tegn fra navnet på et lag i boksen over kartet."""
ROWS = 6
"""Hvor mange egenskaper som vises fra hvert lag."""
DULL = re.compile(
    r"(ogc_)?fid|(object|gml_|feature|global)?id|lokalid|navnerom|versjonid|identifikasjon|uuid|serie|ref"
    r"|(shape|st|geom|geometry)?[_.]?(area|length|leng|perimeter)(\(.*\))?|geom(etry)?|geometri",
    re.IGNORECASE,
)
"""Felt som ikke sier noe om arealet."""
Codes = Mapping[str, Mapping[str, str]]


def style_folder() -> Path:
    data = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(data) / "ardig" / "stiler"


def style_file(key: str) -> Path:
    """Filen med stilen brukeren har gitt laget. Den ligger ikke ved siden av dataene, for de kan være delt."""
    return style_folder() / f"{hashlib.sha256(key.encode()).hexdigest()[:24]}.qml"


class LoadError(Exception):
    """Et lag som ikke kan leses, med årsaken."""


@dataclass
class Support:
    """Et støttelag. En SOSI-fil kan gi flere kartlag, og de andre kildene gir ett."""

    layers: list[QgsMapLayer]
    note: str = ""
    """Noe brukeren må vite om det som ble lest."""

    def __post_init__(self):
        self._indexes: dict[str, QgsSpatialIndex] = {}
        for layer in self.layers:
            if isinstance(layer, QgsVectorLayer) and layer.hasSpatialIndex() != QgsFeatureSource.SpatialIndexPresence.SpatialIndexPresent:
                # Ellers leses hele filen hver gang pekeren stopper.
                self._indexes[layer.id()] = QgsSpatialIndex(layer.getFeatures())

    @property
    def main(self) -> QgsMapLayer:
        """Laget som får stilen."""
        return self.layers[0]

    def at(self, place: QgsPointXY, system: QgsCoordinateReferenceSystem, reach: float, words: Words) -> Found | None:
        """Hva laget sier på stedet. ``reach`` er hvor nær en linje eller et punkt må være."""
        for layer in self.layers:
            try:
                move = QgsCoordinateTransform(system, layer.crs(), QgsProject.instance())
                if isinstance(layer, QgsRasterLayer):
                    found = _raster_at(layer, move.transform(place))
                else:
                    found = self._vector_at(layer, place, move, reach, words)
            except QgsCsException:
                continue  # Stedet ligger utenfor området koordinatsystemet gjelder for.
            if found:
                return found
        return None

    def _vector_at(self, layer: QgsVectorLayer, place, move, reach: float, words: Words) -> Found | None:
        surface = layer.geometryType() == Qgis.GeometryType.Polygon
        box = QgsRectangle(place, place)
        if not surface:
            box.grow(reach)
        box = move.transformBoundingBox(box)
        request = QgsFeatureRequest()
        if index := self._indexes.get(layer.id()):
            request.setFilterFids(index.intersects(box))
        else:
            request.setFilterRect(box)
        there = QgsGeometry.fromPointXY(move.transform(place))
        area = QgsGeometry.fromRect(box)
        hits = [
            (feature.geometry().distance(there), number, feature)
            for number, feature in enumerate(layer.getFeatures(request))
            if feature.geometry().intersects(there if surface else area)
        ]
        if not hits:
            return None
        rows, left_out = words.describe(layer, min(hits)[2])
        return Found(rows, left_out, len(hits) - 1)


@dataclass
class Found:
    rows: list[tuple[str, str]]
    left_out: int = 0
    """Antall egenskaper som ikke fikk plass."""
    others: int = 0
    """Antall andre objekter på samme sted."""


CODED = ("ValueMap", "ValueRelation", "RelationReference")
"""Felt der laget selv har et navn på hver kode."""


class Words:
    """Navn på egenskaper og koder, fra spesifikasjonen og fra laget selv."""

    def __init__(self, codes: Codes, titles: Mapping[str, str]):
        self._codes, self._titles = codes, titles

    def describe(self, layer: QgsVectorLayer, feature: QgsFeature) -> tuple[list[tuple[str, str]], int]:
        rows = []
        for number, field in enumerate(layer.fields()):
            setup = layer.editorWidgetSetup(number)
            if DULL.fullmatch(field.name().split(".")[-1]) or setup.type() == "Hidden":
                continue
            value = feature[number]
            if value is None or str(value) in ("", "NULL"):
                continue
            name = field.name().upper()
            formatter = QgsApplication.fieldFormatterRegistry().fieldFormatter(setup.type())
            text = formatter.representValue(layer, number, setup.config(), None, value)
            known = self._codes.get(name, {})
            if str(value) in known or setup.type() in CODED:
                text = coded(str(value), known.get(str(value), text))
            # SOSI har navnene med store bokstaver.
            plain = field.name().capitalize() if field.name().isupper() else field.name()
            title = layer.attributeAlias(number) or self._titles.get(name) or plain
            rows.append((title, text))
        return rows[:ROWS], max(0, len(rows) - ROWS)


def _raster_at(layer: QgsRasterLayer, place: QgsPointXY) -> Found | None:
    if layer.bandCount() > 2 or layer.providerType() == "wms":
        return None  # Et bilde, der fargene ikke sier noe.
    values = layer.dataProvider().identify(place, QgsRaster.IdentifyFormat.IdentifyFormatValue).results()
    renderer = layer.renderer()
    classes = renderer.classes() if isinstance(renderer, QgsPalettedRasterRenderer) else []
    names = {part.value: part.label for part in classes}
    rows = [
        ("Verdi" if len(values) == 1 else f"Verdi {band}", coded(f"{value:g}".replace(".", ","), names.get(value)))
        for band, value in values.items()
        if value is not None
    ]
    return Found(rows) if rows else None


def load(uri: str, name: str, provider: str, color: str, system: QgsCoordinateReferenceSystem) -> Support:
    """Les laget. Uten eget koordinatsystem får det systemet til filen som er åpen."""
    note = ""
    if provider == "sosi":
        layers, hidden = _read_sosi(uri, name)
        if hidden:
            note = f"{hidden} objekter kan ikke vises"
    else:
        layer = (QgsRasterLayer if provider == "gdal" else QgsVectorLayer)(uri, name, provider)
        if not layer.isValid():
            gone = not Path(uri.split("|")[0]).exists()
            raise LoadError("Filen finnes ikke" if gone else layer.error().summary() or "Filen kunne ikke leses")
        layers = [layer]
    for layer in layers:
        if not layer.crs().isValid():
            layer.setCrs(system)
            note = "Filen oppgir ikke koordinatsystem, så ARDig bruker det samme som i SOSI-filen"
        if isinstance(layer, QgsVectorLayer):
            _, styled = layer.loadDefaultStyle()
            if not styled:
                layer.setRenderer(QgsSingleSymbolRenderer(_symbol(layer, color)))
    support = Support(layers, note)
    style = style_file(uri)
    if style.is_file():
        support.main.loadNamedStyle(str(style))
    return support


def _symbol(layer: QgsVectorLayer, color: str):
    kind = layer.geometryType()
    if kind == Qgis.GeometryType.Polygon:
        fill = QColor(color)
        fill.setAlpha(30)
        look = {"color": fill.name(QColor.NameFormat.HexArgb), "outline_color": color, "outline_width": "0.5"}
        symbol = QgsFillSymbol.createSimple(look)
        symbol.symbolLayer(0).setFillColor(fill)
        return symbol
    if kind == Qgis.GeometryType.Line:
        return QgsLineSymbol.createSimple({"color": color, "width": "0.5"})
    return QgsMarkerSymbol.createSimple({"color": color, "outline_color": "white", "size": "2.6"})


def _read_sosi(path: str, name: str) -> tuple[list[QgsVectorLayer], int]:
    """Flatene, grensene og punktene i filen, og antallet som ikke kan tegnes."""
    try:
        document = Document.read(path)
        kinds: dict[str, list] = {"Polygon": [], "LineString": [], "Point": []}
        hidden = 0
        for group in document.groups:
            if group.name in ("", "HODE", "SLUTT", "DEF", "OBJDEF"):
                continue
            try:
                kind, geometry = _sosi_geometry(document, group)
            except (SosiError, ValueError, IndexError):
                hidden += 1
            else:
                kinds[kind].append((group, geometry))
    except (SosiError, OSError) as error:
        raise LoadError(str(error)) from None
    if kinds["Polygon"]:
        # Grensene rundt flatene er de samme strekene en gang til.
        used = document.surfaces_by_curve
        kinds["LineString"] = [item for item in kinds["LineString"] if item[0].serial not in used]
    layers = [
        _memory_layer(name, kind, items, reference_system(document)) for kind, items in kinds.items() if items
    ]
    if not layers:
        raise LoadError("Filen har ingen objekter som kan vises")
    return layers, hidden


def _sosi_geometry(document: Document, group) -> tuple[str, QgsGeometry]:
    def line(coordinates) -> QgsLineString:
        world = [document.to_world(ne) for ne in coordinates]
        return QgsLineString([float(e) for _, e in world], [float(n) for n, _ in world])

    if group.name == "FLATE":
        outer, *holes = (line(ring_coordinates(document, ring)) for ring in group.rings)
        polygon = QgsPolygon(outer, holes)
        return "Polygon", QgsGeometry(polygon)
    if group.name in CURVES:
        if len(group.coordinates) < 2:
            raise SosiError("for få punkter")
        return "LineString", QgsGeometry(line(group.coordinates))
    if group.name in ("PUNKT", "SYMBOL", "TEKST"):
        north, east = document.to_world(group.coordinates[0])
        return "Point", QgsGeometry.fromPointXY(QgsPointXY(float(east), float(north)))
    raise SosiError("kan ikke tegnes")


def _memory_layer(name: str, kind: str, items: list, system: QgsCoordinateReferenceSystem) -> QgsVectorLayer:
    rows = [(dict(group_values(group)), geometry) for group, geometry in items]
    names = list(dict.fromkeys(name for values, _ in rows for name in values))
    fields = "&".join(f"field={field}:string" for field in names)
    layer = QgsVectorLayer(f"{kind}?{fields}", name, "memory")
    layer.setCrs(system)
    features = []
    for values, geometry in rows:
        feature = QgsFeature(layer.fields())
        feature.setAttributes([", ".join(values.get(field, ())) for field in names])
        feature.setGeometry(geometry)
        features.append(feature)
    layer.dataProvider().addFeatures(features)
    layer.dataProvider().createSpatialIndex()
    layer.updateExtents()
    return layer


class LayerBox(QFrame):
    """Lagene med tallene som slår dem av og på, øverst til høyre i kartet. Vises så lenge tallene gjelder lagene."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setObjectName("layerbox")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text = QLabel()
        self._text.setTextFormat(Qt.TextFormat.RichText)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.addWidget(self._text)
        self.hide()

    def show_rows(self, rows: Iterable[tuple[str, bool]]) -> None:
        """Navnet på hvert lag, og om det er på."""
        lines = []
        for number, (name, on) in enumerate(rows, 1):
            short = escape(name if len(name) <= LONGEST else f"{name[:LONGEST - 1]}…")
            name = f"<b>{short}</b>" if on else short
            lines.append(f"<tr><td><b>{number}</b>&nbsp;&nbsp;</td><td>{'●' if on else '○'}&nbsp;&nbsp;</td><td>{name}</td></tr>")
        self._text.setText(f"<b>Slå kartlag av og på</b><table>{''.join(lines)}</table>")
        self.show()
        self.place()

    @property
    def text(self) -> str:
        return self._text.text()

    def place(self) -> None:
        self.adjustSize()
        self.move(self.parentWidget().width() - self.width() - ROOM, ROOM)


class LayerSign(QFrame):
    """Merket øverst midt i kartet som sier at talltastene gjelder kartlagene."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setObjectName("layersign")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text = QLabel()
        self._text.setTextFormat(Qt.TextFormat.RichText)
        self._text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 6, 16, 7)
        layout.addWidget(self._text)
        self.hide()

    def show_key(self, key: str) -> None:
        """``key`` er tasten som slår modusen på."""
        name = f"{escape(key)}-modus" if key else "Kartlagmodus"
        self._text.setText(f"<b>{name}: 1–9 slår kartlag av og på</b><br>Andre taster og klikk avslutter")
        self.show()
        self.place()

    @property
    def text(self) -> str:
        return self._text.text()

    def place(self) -> None:
        self.adjustSize()
        self.move(max(0, (self.parentWidget().width() - self.width()) // 2), ROOM)


class SupportBox(QFrame):
    """Hva støttelagene sier der pekeren er, nede til venstre i kartet."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setObjectName("supportbox")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text = QLabel()
        self._text.setTextFormat(Qt.TextFormat.RichText)
        self._text.setWordWrap(True)
        self._text.setFixedWidth(280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(self._text)
        self.hide()

    def show_found(self, found: Iterable[tuple[str, Found]], pointer: QPoint | None = None) -> None:
        parts = []
        for name, hit in found:
            rows = "".join(
                f"<tr><td>{escape(title)}&nbsp;&nbsp;</td><td>{escape(text)}</td></tr>" for title, text in hit.rows
            )
            more = [f"{hit.left_out} egenskaper til"] if hit.left_out else []
            more += [f"{hit.others} objekter til på samme sted"] if hit.others else []
            parts.append(f"<b>{escape(name)}</b><table>{rows}</table>" + (f"<i>og {' og '.join(more)}</i>" if more else ""))
        self._text.setText("<br>".join(parts))
        self.setVisible(bool(parts))
        self.place(pointer)

    @property
    def text(self) -> str:
        return self._text.text()

    def place(self, pointer: QPoint | None = None) -> None:
        """Legg boksen nederst, eller øverst når den ellers ville dekket stedet pekeren er."""
        self.adjustSize()
        self.move(ROOM, self.parentWidget().height() - self.height() - ROOM)
        if pointer and self.geometry().adjusted(-ROOM, -3 * ROOM, 3 * ROOM, ROOM).contains(pointer):
            self.move(ROOM, ROOM)
