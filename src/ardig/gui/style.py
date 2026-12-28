"""Farger og symboler i kartet."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMarkerLineSymbolLayer,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsRendererCategory,
    QgsRuleBasedRenderer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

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


def curve_renderer(show_vertices: bool = True) -> QgsRuleBasedRenderer:
    root = QgsRuleBasedRenderer.Rule(None)
    line = QgsLineSymbol.createSimple({"color": "70,70,70", "width": "0.25"})
    root.appendChild(QgsRuleBasedRenderer.Rule(line))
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
