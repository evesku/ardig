"""Tegnforklaringen, prøvene på farger og streker, og knappene som ligger over kartet."""

from __future__ import annotations

from collections.abc import Sequence

from qgis.core import QgsSymbolLayerUtils
from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (
    QFrame,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import fysak
from ...fysak import Mark, Stroke
from ...rules import coded
from ..common import FittedList, named_label
from .style import AREA_TYPES, FYSAK_CANVAS, PEN_STYLES, surface_symbol

PROPERTIES = {
    "ARTRESLAG": ("Treslag", {"31": "Barskog", "32": "Lauvskog", "33": "Blandingsskog", "39": "Ikke tresatt"}),
    "ARSKOGBON": (
        "Bonitet",
        {"11": "Impediment", "12": "Lav", "13": "Middels", "14": "Høy", "15": "Særs høy"},
    ),
    "ARGRUNNF": (
        "Grunnforhold",
        {
            "41": "Blokkmark",
            "42": "Fjell i dagen",
            "43": "Grunnlendt",
            "44": "Jorddekt",
            "45": "Organiske jordlag",
            "46": "Konstruert",
        },
    ),
}


def swatch(code: str, ratio: float, size: QSize = QSize(22, 16)) -> QPixmap:
    """Fargen til arealtypen, med runde hjørner."""
    image = QPixmap(size * ratio)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0.5, 0.5, size.width() - 1, size.height() - 1), 4, 4)
    painter.setClipPath(shape)
    painter.drawPixmap(0, 0, size.width(), size.height(), QgsSymbolLayerUtils.symbolPreviewPixmap(surface_symbol(code), size * ratio))
    painter.setClipping(False)
    painter.setPen(QPen(QColor(0, 0, 0, 70), 1))
    painter.drawPath(shape)
    painter.end()
    return image


def stroke_swatch(stroke: Stroke, ratio: float, size: QSize = QSize(22, 16)) -> QPixmap:
    """En prøve på streken, med samme bakgrunn som kartet har da."""
    pixmap = QPixmap(size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(QColor(FYSAK_CANVAS))
    painter = QPainter(pixmap)
    pen = QPen(QColor(*stroke.color), max(1.5, stroke.width * 4))
    pen.setStyle(Qt.PenStyle.DashLine if isinstance(stroke.pattern, tuple) else PEN_STYLES[stroke.pattern])
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.setPen(pen)
    painter.drawLine(0, size.height() // 2, size.width(), size.height() // 2)
    painter.end()
    return pixmap


def mark_swatch(mark: Mark, ratio: float, size: QSize = QSize(22, 16)) -> QPixmap:
    """Merket slik det er i kartet, men mindre."""
    pixmap = QPixmap(size * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(QColor(FYSAK_CANVAS))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color, middle = QColor(*mark.color), QRectF(6, 3, 10, 10)
    painter.setPen(QPen(color, 1.5))
    if mark.shape == fysak.FILL:
        painter.fillRect(QRectF(0, 0, size.width(), size.height()), color)
    elif mark.shape == fysak.HATCH:
        painter.fillRect(QRectF(0, 0, size.width(), size.height()), QBrush(color, Qt.BrushStyle.BDiagPattern))
    elif mark.shape == fysak.CIRCLE:
        painter.drawEllipse(middle)
    elif mark.shape == fysak.SQUARE:
        painter.drawRect(middle)
    elif mark.shape == fysak.LINE:
        painter.drawLine(4, 8, 18, 8)
    elif mark.shape == fysak.DIAMOND:
        painter.drawPolygon([QPointF(11, 3), QPointF(16, 8), QPointF(11, 13), QPointF(6, 8)])
    else:
        font = QFont(fysak.FONT)
        font.setPixelSize(14)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, size.width(), size.height()), Qt.AlignmentFlag.AlignCenter, mark.text)
    painter.end()
    return pixmap


class Legend(FittedList):
    def __init__(self):
        super().__init__()
        self.setObjectName("legend")
        self.setIconSize(QSize(22, 16))
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def fill(self, area_types: set[str], strokes: Sequence[Stroke] = (), marks: Sequence[Mark] = ()) -> None:
        """Påvisningene fra en kontroll, strekene når grensene er tegnet som i FYSAK, og arealtypene."""
        self.clear()
        for mark in {mark.name: mark for mark in marks}.values():
            item = QListWidgetItem(mark.name)
            item.setData(Qt.ItemDataRole.DecorationRole, mark_swatch(mark, self.devicePixelRatioF()))
            self.addItem(item)
        for stroke in strokes:
            item = QListWidgetItem(stroke.name)
            item.setData(Qt.ItemDataRole.DecorationRole, stroke_swatch(stroke, self.devicePixelRatioF()))
            self.addItem(item)
        for code, (label, _) in AREA_TYPES.items():
            if code in area_types:
                item = QListWidgetItem(coded(code, label))
                item.setData(Qt.ItemDataRole.DecorationRole, swatch(code, self.devicePixelRatioF()))
                self.addItem(item)


class LegendBox(QFrame):
    """Tegnforklaringen oppå kartet, ved siden av knappene."""

    def __init__(self, canvas, buttons: QWidget, legend: Legend):
        super().__init__(canvas)
        self.setObjectName("legendbox")
        self._buttons, self._legend = buttons, legend
        legend.setFixedWidth(190)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(named_label("heading", "Tegnforklaring"))
        layout.addWidget(legend)
        for widget in (canvas, buttons, legend):
            widget.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move):
            self._place()
        return False

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._place()

    def _place(self) -> None:
        self.adjustSize()
        beside = self._buttons.geometry()
        self.move(beside.left() - self.width() - 8, beside.bottom() - self.height() + 1)


class MapButtons(QFrame):
    """Zoomknapper nederst til høyre i kartet."""

    def __init__(self, canvas):
        super().__init__(canvas)
        self.setObjectName("mapbuttons")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(2)
        canvas.installEventFilter(self)

    def add(self, action) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(20, 20))
        self._layout.addWidget(button)
        self._place()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False

    def _place(self) -> None:
        self.adjustSize()
        area = self.parentWidget().rect()
        self.move(area.right() - self.width() - 15, area.bottom() - self.height() - 15)
