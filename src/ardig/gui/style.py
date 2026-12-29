"""Farger og symboler i kartet."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsFontMarkerSymbolLayer,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMarkerLineSymbolLayer,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsRendererCategory,
    QgsRuleBasedLabeling,
    QgsRuleBasedRenderer,
    QgsSimpleFillSymbolLayer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsSymbol,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase

from .. import fysak

SIGN_FONT = Path(__file__).parent / "fonts" / "ARsymboler.ttf"

# Fargene følger presentasjonsreglene for FKB-AR5. 99 har ingen farge der.
AREA_TYPES = {
    "21": ("Fulldyrka jord", "255,209,110"),
    "22": ("Overflatedyrka jord", "255,255,76"),
    "23": ("Innmarksbeite", "255,255,173"),
    "30": ("Skog", "158,204,115"),
    "50": ("Åpen fastmark", "217,217,217"),
    "60": ("Myr", "115,223,255"),
    "11": ("Bebygd", "252,219,214"),
    "12": ("Samferdsel", "179,120,76"),
    "70": ("Snøisbre", "230,255,255"),
    "81": ("Ferskvann", "145,231,255"),
    "82": ("Hav", "204,254,254"),
    "99": ("Ikke kartlagt", "255,255,255"),
}
LABEL_CANDIDATES = 0.2
"""Plassene QGIS prøver for et arealtall, per kvadratcentimeter av flaten.

Standarden er 2,5. Da går nesten hele tegnetiden med til å prøve plasser i de
største flatene, og nesten ingen flere tall får plass.
"""
VERTEX_SCALE = 2500
"""Punktene på grensene tegnes bare når kartet er nærmere enn dette."""


def surface_symbol(area_type: str) -> QgsFillSymbol:
    _, color = AREA_TYPES.get(area_type, ("", "240,240,240"))
    # Myr og ferskvann har nesten samme farge, så myr får vannrette striper.
    fill = "255,255,255" if area_type == "60" else color
    symbol = QgsFillSymbol.createSimple({"color": fill, "outline_style": "no"})
    if area_type == "60":
        stripes = QgsLinePatternFillSymbolLayer()
        stripes.setLineAngle(0)
        stripes.setDistance(1.4)
        stripes.setSubSymbol(QgsLineSymbol.createSimple({"color": color, "width": "0.6"}))
        symbol.appendSymbolLayer(stripes)
    return symbol


def surface_renderer(area_types: set[str]) -> QgsCategorizedSymbolRenderer:
    categories = [
        QgsRendererCategory(code, surface_symbol(code), label)
        for code, (label, _) in AREA_TYPES.items()
        if code in area_types
    ]
    # Tom verdi fanger opp alle andre.
    categories.append(QgsRendererCategory("", surface_symbol(""), "Andre flater"))
    return QgsCategorizedSymbolRenderer("artype", categories)


def remark_symbol() -> QgsFillSymbol:
    """Omriss rundt flater med merknader. Fyllet er tomt, så arealtypen synes."""
    return QgsFillSymbol.createSimple({"style": "no", "outline_color": "230,85,0", "outline_width": "0.6"})


def curve_renderer(
    show_vertices: bool = True, styles: Mapping[str, tuple[fysak.Stroke, ...]] | None = None
) -> QgsRuleBasedRenderer:
    """Grå grenser, eller med ``styles`` strekene fra FYSAK for hver verdi av feltet ``stil``."""
    root = QgsRuleBasedRenderer.Rule(None)
    if styles is None:
        root.appendChild(QgsRuleBasedRenderer.Rule(QgsLineSymbol.createSimple({"color": "70,70,70", "width": "0.25"})))
    for key, strokes in (styles or {}).items():
        symbol = QgsLineSymbol([stroke_layer(stroke) for stroke in strokes])
        root.appendChild(QgsRuleBasedRenderer.Rule(symbol, 0, 0, f"\"stil\" = '{key}'"))
    if not show_vertices:
        return QgsRuleBasedRenderer(root)

    markers = QgsMarkerLineSymbolLayer(False)
    markers.setPlacements(Qgis.MarkerLinePlacements(Qgis.MarkerLinePlacement.Vertex))
    markers.setSubSymbol(
        QgsMarkerSymbol.createSimple(
            {"name": "square", "color": "255,255,255", "outline_color": "70,70,70", "size": "1.4"}
        )
    )
    vertices = QgsLineSymbol([markers])
    root.appendChild(QgsRuleBasedRenderer.Rule(vertices, 0, VERTEX_SCALE))
    return QgsRuleBasedRenderer(root)


PLAIN = fysak.Stroke("Grense", fysak.BLACK, 0.3)
"""Streken når bare grensene vises, så flybildet synes under dem."""


def plain_renderer() -> QgsSingleSymbolRenderer:
    return QgsSingleSymbolRenderer(QgsLineSymbol([stroke_layer(PLAIN)]))


FYSAK_CANVAS = "#7b8380"
"""Bakgrunnen når grensene er tegnet som i FYSAK. Gult synes ikke på en lys bakgrunn, og svart ikke på en mørk."""
PEN_STYLES = {
    fysak.SOLID: Qt.PenStyle.SolidLine,
    fysak.DASH: Qt.PenStyle.DashLine,
    fysak.DOT: Qt.PenStyle.DotLine,
    fysak.DASH_DOT: Qt.PenStyle.DashDotLine,
    fysak.DASH_DOT_DOT: Qt.PenStyle.DashDotDotLine,
}


def stroke_layer(stroke: fysak.Stroke) -> QgsSimpleLineSymbolLayer:
    layer = QgsSimpleLineSymbolLayer(QColor(*stroke.color), stroke.width)
    if isinstance(stroke.pattern, tuple):
        layer.setUseCustomDashPattern(True)
        layer.setCustomDashVector(list(stroke.pattern))
    else:
        layer.setPenStyle(PEN_STYLES[stroke.pattern])
    return layer


def load_sign_font() -> None:
    """Gjør skriften med AR5-symbolene kjent for Qt, hvis den ikke er det."""
    try:
        families = QFontDatabase.families()
    except TypeError:  # Qt 5
        families = QFontDatabase().families()
    if fysak.FONT not in families:
        QFontDatabase.addApplicationFont(str(SIGN_FONT))


def sign_places(signs: tuple[fysak.Sign, ...]) -> list[float]:
    """Hvor langt til høyre for punktet hvert tegn står, i millimeter."""
    places, right = [], 0.0
    for sign in signs:
        right += sign.step if places else 0.0
        places.append(right)
    return places


def point_symbol(signs: tuple[fysak.Sign, ...]) -> QgsMarkerSymbol:
    """Signaturen til et punkt."""
    layers = []
    for sign, right in zip(signs, sign_places(signs)):
        color = QColor(*sign.color)
        if not sign.text:
            layer = QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Square, sign.size)
            layer.setColor(QColor(0, 0, 0, 0))
            layer.setStrokeColor(color)
            layer.setStrokeWidth(0.4)
        else:
            layer = QgsFontMarkerSymbolLayer(QFont().family() if sign.plain else fysak.FONT, sign.text, color=color)
            layer.setSize(sign.size)
        layer.setOffset(QPointF(right, 0.0))
        layers.append(layer)
    if not layers:
        layers = [QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Cross2, 3.5)]
        layers[0].setStrokeColor(QColor(*fysak.MAGENTA))
    return QgsMarkerSymbol(layers)


def point_renderer(styles: Mapping[str, tuple[fysak.Sign, ...]]) -> QgsCategorizedSymbolRenderer:
    categories = [QgsRendererCategory(key, point_symbol(signs), "") for key, signs in styles.items()]
    return QgsCategorizedSymbolRenderer("stil", categories)


def control_symbol(mark: fysak.Mark) -> QgsSymbol:
    """Tegnet ved punktet, eller fargen på flaten."""
    color = QColor(*mark.color)
    if mark.shape == fysak.FILL:
        color.setAlpha(110)
        return QgsFillSymbol([QgsSimpleFillSymbolLayer(color, strokeStyle=Qt.PenStyle.NoPen)])
    if mark.shape == fysak.HATCH:
        pattern = QgsLinePatternFillSymbolLayer()
        pattern.setLineAngle(45)
        pattern.setDistance(2)
        pattern.setSubSymbol(QgsLineSymbol([QgsSimpleLineSymbolLayer(color, 0.3)]))
        return QgsFillSymbol([pattern])
    if mark.shape == fysak.SIGN:
        layers = []
        # Skriften er svart med en hvit kant rundt, så den synes på alle farger.
        for ink, edge in ((QColor(*fysak.WHITE), 1.0), (color, 0.0)):
            layer = QgsFontMarkerSymbolLayer(fysak.FONT, mark.text, color=ink)
            layer.setSize(mark.size)
            layer.setStrokeColor(ink)
            layer.setStrokeWidth(edge)
            layers.append(layer)
    else:
        shapes = Qgis.MarkerShape
        known = {fysak.CIRCLE: shapes.Circle, fysak.SQUARE: shapes.Square, fysak.DIAMOND: shapes.Diamond}
        layer = QgsSimpleMarkerSymbolLayer(known.get(mark.shape, shapes.Line), mark.size)
        layer.setColor(QColor(0, 0, 0, 0))
        layer.setStrokeColor(color)
        layer.setStrokeWidth(0.6)
        if mark.shape == fysak.LINE:
            layer.setAngle(90)
        layers = [layer]
    for layer in layers:
        # Forskyvningen dreies med tegnet, så en liggende strek flyttes langs sin egen akse.
        layer.setOffset(QPointF(-mark.up, 0) if mark.shape == fysak.LINE else QPointF(0, -mark.up))
    return QgsMarkerSymbol(layers)


def control_renderer(marks: Mapping[str, fysak.Mark], text: str) -> QgsCategorizedSymbolRenderer:
    """``text`` er stilen til steder som bare har tekst. QGIS skriver ikke tekst uten et symbol."""
    categories = [QgsRendererCategory(key, control_symbol(mark), mark.name) for key, mark in marks.items()]
    nothing = QgsMarkerSymbol.createSimple({"name": "circle", "color": "0,0,0,0", "outline_style": "no"})
    return QgsCategorizedSymbolRenderer("stil", [*categories, QgsRendererCategory(text, nothing, "")])


def note_labeling(notes: Mapping[str, fysak.Note] = fysak.NOTES) -> QgsRuleBasedLabeling:
    """Tekstene ved punktene, på faste steder."""
    root = QgsRuleBasedLabeling.Rule(None)
    for name, note in notes.items():
        text = QgsTextFormat()
        text.setSize(note.height)
        text.setSizeUnit(Qgis.RenderUnit.Millimeters)
        text.setColor(QColor(*note.color))
        if min(note.color) > 128:
            # Lyse tekster må ha en mørk kant for å synes på de lyse flatene.
            buffer = QgsTextBufferSettings()
            buffer.setEnabled(True)
            buffer.setSize(0.5)
            buffer.setColor(QColor(60, 60, 60))
            text.setBuffer(buffer)
        settings = QgsPalLayerSettings()
        settings.fieldName = name
        settings.placement = Qgis.LabelPlacement.OverPoint
        settings.quadOffset = Qgis.LabelQuadrantPosition.AboveRight
        settings.xOffset, settings.yOffset = note.right, -note.up
        settings.offsetUnits = Qgis.RenderUnit.Millimeters
        settings.setFormat(text)
        root.appendChild(QgsRuleBasedLabeling.Rule(settings, 0, 0, f"\"{name}\" <> ''"))
    return QgsRuleBasedLabeling(root)


def area_text(square_metres: Decimal, decimals: int = 2) -> str:
    """Arealet i dekar, skrevet på norsk: 1 234,50 daa."""
    daa = (square_metres / 1000).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f"{daa:,}".replace(",", "\N{NO-BREAK SPACE}").replace(".", ",") + " daa"


def area_label(square_metres: Decimal) -> str:
    """Kortere tekst til kartet. Små flater trenger to desimaler."""
    return area_text(square_metres, 1 if square_metres >= 1000 else 2)


def area_labeling(field: str) -> QgsVectorLayerSimpleLabeling:
    """Arealtall som bare tegnes der de får plass inne i flaten."""
    buffer = QgsTextBufferSettings()
    buffer.setEnabled(True)
    buffer.setSize(0.8)
    buffer.setColor(QColor(255, 255, 255))
    text = QgsTextFormat()
    text.setSize(9)
    text.setColor(QColor(40, 40, 40))
    text.setBuffer(buffer)
    settings = QgsPalLayerSettings()
    settings.fieldName = field
    settings.placement = Qgis.LabelPlacement.Horizontal
    settings.fitInPolygonOnly = True
    settings.setFormat(text)
    return QgsVectorLayerSimpleLabeling(settings)
