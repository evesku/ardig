"""Sidepanelet og knappene som ligger over kartet."""

from __future__ import annotations

from decimal import Decimal

from qgis.core import QgsSymbolLayerUtils
from qgis.PyQt.QtCore import QEvent, QRectF, QSize, Qt
from qgis.PyQt.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .properties_panel import PropertyEditor
from .style import AREA_TYPES, area_text, surface_symbol

WIDTH = 320
HEIGHT, EDITOR_HEIGHT = 204, 304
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


def _label(name: str, text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    return label


Changes = list[tuple[int, str, Decimal, Decimal]]
"""Flatene som endres: nummer, arealtype, areal før og areal etter."""


def _change_rows(changes: Changes) -> list[tuple[str, str]]:
    rows = []
    for _, code, before, after in changes[:4]:
        sign = "+" if after >= before else "−"
        name = AREA_TYPES.get(code, (code, ""))[0]
        rows.append((name, f"{area_text(after)}  ({sign}{area_text(abs(after - before))})"))
    return rows


class SurfacePanel(QWidget):
    """Flaten under pekeren, eller den som er valgt. Mens en grense dras, vises arealet før og etter.

    ``editor`` erstatter radene med egenskaper når en flate er valgt.
    """

    def __init__(self):
        super().__init__()
        # Fast høyde, ellers hopper resten av panelet når pekeren flyttes.
        self.setFixedHeight(HEIGHT)
        self.editor = PropertyEditor()
        self.editor.hide()
        self._swatch = QLabel()
        self._kind = _label("kind")
        self._serial = _label("muted")
        self._area = _label("area")
        self._hint = _label("hint", "Pek på en flate i kartet for å se areal og egenskaper. Klikk på den for å endre, og hold Shift for å velge flere.")
        self._hint.setWordWrap(True)
        self._remark = _label("remark")
        self._remark.setWordWrap(True)
        self._rows = [(_label("muted"), QLabel()) for _ in range(4)]

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(self._swatch, 0, 0)
        grid.addWidget(self._kind, 0, 1)
        grid.addWidget(self._serial, 0, 2, Qt.AlignmentFlag.AlignRight)
        grid.setColumnStretch(1, 1)
        rows = QGridLayout()
        rows.setVerticalSpacing(5)
        for row, (name, value) in enumerate(self._rows):
            rows.addWidget(name, row, 0)
            rows.addWidget(value, row, 1, Qt.AlignmentFlag.AlignRight)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._hint)
        layout.addLayout(grid)
        layout.addWidget(self._area)
        layout.addLayout(rows)
        layout.addWidget(self.editor)
        layout.addWidget(self._remark)
        layout.addStretch(1)
        self.clear()

    def clear(self) -> None:
        for widget in (self._swatch, self._kind, self._serial, self._area, self._remark):
            widget.hide()
        self._fill([])
        self.editor.hide()
        self._hint.show()

    def set_editing(self, on: bool) -> None:
        """Gi plass til nedtrekkslistene så lenge en flate er valgt."""
        self.setFixedHeight(EDITOR_HEIGHT if on else HEIGHT)

    def show_surface(
        self,
        serial: int,
        values: dict[str, str],
        area: Decimal | None,
        remarks: list[str],
        editing: bool = False,
    ) -> None:
        code = values.get("ARTYPE") or ""
        self._hint.hide()
        self._swatch.setPixmap(swatch(code, self.devicePixelRatioF()))
        self._swatch.show()
        self._title(AREA_TYPES.get(code, (code or "Ukjent arealtype", ""))[0], f"Flate {serial}")
        self._area.setText(area_text(area) if area is not None else "Uten areal")
        self._area.show()
        rows = [
            (label, names[values[key]])
            for key, (label, names) in PROPERTIES.items()
            if values.get(key) in names
        ]
        self._fill([] if editing else rows)
        self.editor.setVisible(editing)
        self._show_remarks(remarks)

    def show_selection(self, count: int, area: Decimal, with_remarks: int, editing: bool) -> None:
        """Flere flater som er valgt samtidig, med samlet areal."""
        for widget in (self._hint, self._swatch):
            widget.hide()
        self._title(f"{count} flater er valgt", "")
        self._area.setText(area_text(area))
        self._area.show()
        self._fill([])
        self.editor.setVisible(editing)
        self._show_remarks([f"{with_remarks} av dem har merknader"] if with_remarks else [])

    def show_change(self, changes: Changes, remarks: list[str]) -> None:
        self._hint.hide()
        self._swatch.hide()
        self._area.hide()
        self.editor.hide()
        self._title("Areal etter endring", "")
        self._fill(_change_rows(changes))
        self._show_remarks(remarks)

    def show_split(self, areas: list[Decimal], remarks: list[str]) -> None:
        """Arealet av hver del, den største først."""
        rows = [(f"Del {number}", area_text(area)) for number, area in enumerate(areas, 1)]
        if len(rows) > 4:
            rows = [*rows[:3], (f"og {len(rows) - 3} til", "")]
        self._show_areas("Areal etter deling", rows, remarks)

    def show_island(self, island: Decimal, changes: Changes, remarks: list[str]) -> None:
        """Den nye flaten, og hva som er igjen av flatene den tar av."""
        self._show_areas("Areal av ny flate", [("Ny flate", area_text(island)), *_change_rows(changes)], remarks)

    def _show_areas(self, title: str, rows: list[tuple[str, str]], remarks: list[str]) -> None:
        for widget in (self._hint, self._swatch, self._area, self.editor):
            widget.hide()
        self._title(title, "")
        self._fill(rows)
        self._show_remarks(remarks)

    def show_merge(self, area: Decimal, kept: str, remarks: list[str]) -> None:
        """Arealet når naboen under pekeren blir med, og arealtypen flaten beholder."""
        for widget in (self._hint, self._swatch, self.editor):
            widget.hide()
        self._title("Areal etter sammenslåing", "")
        self._area.setText(area_text(area))
        self._area.show()
        self._fill([("Beholder", kept)])
        self._show_remarks(remarks)

    def show_rejected(self, reason: str) -> None:
        """Ingen arealer, for punktet kan ikke slippes her."""
        for widget in (self._hint, self._swatch, self._area, self.editor):
            widget.hide()
        self._title("Ikke lov her", "")
        self._fill([])
        self._show_remarks([reason])

    def _title(self, kind: str, serial: str) -> None:
        self._kind.setText(kind)
        self._serial.setText(serial)
        self._kind.show()
        self._serial.show()

    def _fill(self, rows: list[tuple[str, str]]) -> None:
        for index, (name, value) in enumerate(self._rows):
            shown = index < len(rows)
            if shown:
                name.setText(rows[index][0])
                value.setText(rows[index][1])
            name.setVisible(shown)
            value.setVisible(shown)

    def _show_remarks(self, remarks: list[str]) -> None:
        if len(remarks) > 4:
            remarks = [*remarks[:3], f"og {len(remarks) - 3} til"]
        self._remark.setText("\n".join(remarks))
        self._remark.setVisible(bool(remarks))


class FittedList(QListWidget):
    """En liste som er så høy som innholdet, så hele panelet ruller under ett."""

    def __init__(self):
        super().__init__()
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.model().rowsInserted.connect(self._fit)
        self.model().rowsRemoved.connect(self._fit)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._fit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fit()

    def _fit(self, *_args) -> None:
        self.setFixedHeight(sum(self.sizeHintForRow(row) for row in range(self.count())) + 4)


class Legend(FittedList):
    def __init__(self):
        super().__init__()
        self.setObjectName("legend")
        self.setIconSize(QSize(22, 16))
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def fill(self, area_types: set[str]) -> None:
        self.clear()
        for code, (label, _) in AREA_TYPES.items():
            if code in area_types:
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.DecorationRole, swatch(code, self.devicePixelRatioF()))
                self.addItem(item)


class SidePanel(QScrollArea):
    """Seksjoner under hverandre, med overskrift og en tynn strek mellom."""

    def __init__(self):
        super().__init__()
        self.setObjectName("side")
        self.setFixedWidth(WIDTH)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(20, 16, 20, 14)
        self._layout.setSpacing(10)
        self._layout.addStretch(1)
        self.setWidget(body)

    def add(self, title: str, content: QWidget) -> list[QWidget]:
        """Legg til en seksjon nederst. Svaret er alt som må skjules når seksjonen skal bort."""
        end = self._layout.count() - 1
        widgets = [content]
        if title:
            widgets.insert(0, _label("heading", title))
        if end:
            rule = _label("rule")
            rule.setFixedHeight(1)
            widgets.insert(0, rule)
        for offset, widget in enumerate(widgets):
            self._layout.insertWidget(end + offset, widget)
        return widgets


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
