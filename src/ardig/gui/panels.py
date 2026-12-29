"""Sidepanelet og knappene som ligger over kartet."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from qgis.core import QgsSymbolLayerUtils
from qgis.PyQt.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import fysak
from ..fysak import Mark, Stroke
from .properties_panel import DetailEditor, PropertyEditor
from .style import AREA_TYPES, FYSAK_CANVAS, PEN_STYLES, area_text, surface_symbol

WIDTH = 320
HEIGHT, EDITOR_HEIGHT, TEXT_HEIGHT = 204, 280, 31
TITLE_HEIGHT, DETAIL_HEIGHT = 40, 31
LEAST = 280
"""Høyden panelet for flaten kan krympe til i et lavt vindu, før det må rulles."""
PADDING = 6
"""Luft rundt teksten i en fane."""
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
        self.text = self.editor.add_text()
        self.editor.hide()
        self.details = DetailEditor()
        self.details.hide()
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
        layout.addWidget(self.details)
        layout.addWidget(self._remark)
        layout.addStretch(1)
        self.clear()

    def clear(self) -> None:
        for widget in (self._swatch, self._kind, self._serial, self._area, self._remark):
            widget.hide()
        self._fill([])
        self.editor.hide()
        self.details.hide()
        self._hint.show()

    def set_editing(self, on: bool, boundary: bool = False) -> None:
        """Gi plass til feltene så lenge en flate eller grense er valgt."""
        room = 0 if self.text.isHidden() else TEXT_HEIGHT
        rows = DETAIL_HEIGHT * len(self.details.fields)
        self.setFixedHeight((TITLE_HEIGHT if boundary else EDITOR_HEIGHT + room if on else HEIGHT) + rows)

    def commit(self) -> None:
        """Skriv det brukeren holder på med i feltene."""
        self.text.commit()
        self.details.commit()

    def show_surface(
        self,
        serial: int,
        values: dict[str, str],
        area: Decimal | None,
        remarks: list[str],
        editing: bool = False,
        formed: bool = True,
        text: tuple[str, str] = ("", ""),
    ) -> None:
        """``text`` er navnet på friteksten, og innholdet."""
        code = values.get("ARTYPE") or ""
        self._hint.hide()
        self._swatch.setPixmap(swatch(code, self.devicePixelRatioF()))
        self._swatch.show()
        self._title(AREA_TYPES.get(code, (code or "Ukjent arealtype", ""))[0], f"{'Flate' if formed else 'Punkt'} {serial}")
        self._area.setText(area_text(area) if area is not None else "Uten areal" if formed else "Ikke dannet")
        self._area.show()
        rows = [
            (label, names[values[key]])
            for key, (label, names) in PROPERTIES.items()
            if values.get(key) in names
        ]
        if text[1]:
            rows.append((text[0], self.fontMetrics().elidedText(text[1], Qt.TextElideMode.ElideRight, 170)))
        self._fill([] if editing else rows)
        self.editor.setVisible(editing)
        self.details.setVisible(bool(self.details.fields))
        self._show_remarks(remarks)

    def show_selection(self, count: int, area: Decimal | None, with_remarks: int, editing: bool) -> None:
        """Flere flater som er valgt samtidig, med samlet areal. None når de ikke er dannet."""
        for widget in (self._hint, self._swatch):
            widget.hide()
        self._title(f"{count} flater er valgt", "")
        self._area.setText("Ikke dannet" if area is None else area_text(area))
        self._area.show()
        self._fill([])
        self.editor.setVisible(editing)
        self.details.setVisible(bool(self.details.fields))
        self._show_remarks([f"{with_remarks} av dem har merknader"] if with_remarks else [])

    def show_boundary(self, serial: int, name: str) -> None:
        """En grense som er valgt, med egenskapene den må ha."""
        for widget in (self._hint, self._swatch, self._area, self.editor):
            widget.hide()
        self._title(name, f"Grense {serial}")
        self._fill([])
        self.details.setVisible(bool(self.details.fields))
        self._show_remarks([])

    def show_change(self, changes: Changes, remarks: list[str]) -> None:
        self._hint.hide()
        self._swatch.hide()
        self._area.hide()
        self.editor.hide()
        self.details.hide()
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
        for widget in (self._hint, self._swatch, self._area, self.editor, self.details):
            widget.hide()
        self._title(title, "")
        self._fill(rows)
        self._show_remarks(remarks)

    def show_merge(self, area: Decimal, kept: str, remarks: list[str]) -> None:
        """Arealet når naboen under pekeren blir med, og arealtypen flaten beholder."""
        for widget in (self._hint, self._swatch, self.editor, self.details):
            widget.hide()
        self._title("Areal etter sammenslåing", "")
        self._area.setText(area_text(area))
        self._area.show()
        self._fill([("Beholder", kept)])
        self._show_remarks(remarks)

    def show_rejected(self, reason: str) -> None:
        """Ingen arealer, for punktet kan ikke slippes her."""
        for widget in (self._hint, self._swatch, self._area, self.editor, self.details):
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


class Shrinking(QScrollArea):
    """Innholdet i full høyde når det er plass. I et lavt vindu krymper det og kan rulles."""

    def __init__(self, content: QWidget):
        super().__init__()
        self.setObjectName("shrinking")
        content.setObjectName("sidebody")
        self.setWidget(content)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content.installEventFilter(self)
        self._fit()

    def _fit(self) -> None:
        height = self.widget().minimumHeight()
        self.setMinimumHeight(min(height, LEAST))
        self.setMaximumHeight(height)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self.widget().minimumHeight())

    def eventFilter(self, watched, event) -> bool:
        if watched is self.widget() and event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self._fit()
        return False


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


class ColumnList(FittedList):
    """En kort liste i to kolonner. Den fylles nedover, som en vanlig liste."""

    def __init__(self):
        super().__init__()
        self.setFlow(QListWidget.Flow.TopToBottom)
        self.setWrapping(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self, *_args) -> None:
        height = max((self.sizeHintForRow(row) for row in range(self.count())), default=0)
        size = QSize(self.viewport().width() // 2, height)
        if height and size != self.gridSize():
            self.setGridSize(size)
        self.setFixedHeight((self.count() + 1) // 2 * height + 4)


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
                item = QListWidgetItem(label)
                item.setData(Qt.ItemDataRole.DecorationRole, swatch(code, self.devicePixelRatioF()))
                self.addItem(item)


class SidePanel(QWidget):
    """Det som trengs hele tiden står fast øverst. Resten får plassen under, og ruller bare i et lavt vindu."""

    def __init__(self):
        super().__init__()
        self.setObjectName("side")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(WIDTH)
        self._fixed = QVBoxLayout()
        self._fixed.setContentsMargins(20, 16, 20, 10)
        self._fixed.setSpacing(10)
        body = QWidget()
        body.setObjectName("sidebody")
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(20, 0, 20, 10)
        self._layout.setSpacing(8)
        scroll = self._scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._fixed)
        layout.addWidget(scroll, 1)

    def add_fixed(self, content: QWidget) -> list[QWidget]:
        """Legg til noe som alltid vises. Svaret er alt som må skjules når det skal bort."""
        widgets = [_rule(), content] if self._fixed.count() else [content]
        for widget in widgets:
            self._fixed.addWidget(widget)
        return widgets

    def add_fixed_fold(self, fold: Fold, content: QWidget) -> None:
        """La linjen alltid vises, mens innholdet åpnes under det faste, der det kan rulles."""
        self.add_fixed(fold)
        self._layout.addWidget(content)
        fold.opened.connect(lambda: self._scroll.verticalScrollBar().setValue(0))

    def add(self, content: QWidget, stretch: int = 0) -> list[QWidget]:
        """Legg til noe under det faste. Med ``stretch`` får det plassen som er til overs."""
        rule = _rule()
        self._layout.addWidget(rule)
        self._layout.addWidget(content, stretch)
        if isinstance(content, Fold):
            # Innholdet får plassen sin først når Qt har regnet ut høyden.
            content.opened.connect(lambda: QTimer.singleShot(0, lambda: self._scroll.ensureWidgetVisible(content, 0, 10)))
        return [rule, content]


def _rule() -> QLabel:
    rule = _label("rule")
    rule.setFixedHeight(1)
    return rule


class Tabs(QWidget):
    """Paneler på samme plass, for bare ett er i bruk om gangen. Fanene viser hvor mye som gjenstår i hvert."""

    def __init__(self):
        super().__init__()
        self._buttons: list[QToolButton] = []
        self._names: list[str] = []
        self._pages = QStackedWidget()
        self._pages.currentChanged.connect(self._fit)
        self._group = QButtonGroup(self)
        self._row = QHBoxLayout()
        self._row.setSpacing(4)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(self._row)
        layout.addWidget(self._pages, 1)

    def add(self, name: str, page: QWidget) -> None:
        button = QToolButton()
        button.setObjectName("tab")
        button.setCheckable(True)
        button.setText(f"{name}\n")
        button.setAccessibleName(name)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.clicked.connect(lambda: self.show_page(page))
        self._group.addButton(button)
        self._row.addWidget(button, 1)
        self._buttons.append(button)
        self._names.append(name)
        self._pages.addWidget(page)
        self._fit()
        self._buttons[self._pages.currentIndex()].setChecked(True)

    def _fit(self, *_args) -> None:
        """Bare siden som vises skal bestemme hvor mye plass som trengs."""
        for number in range(self._pages.count()):
            shown = number == self._pages.currentIndex()
            policy = QSizePolicy.Policy.Preferred if shown else QSizePolicy.Policy.Ignored
            self._pages.widget(number).setSizePolicy(QSizePolicy.Policy.Ignored, policy)

    @property
    def current(self) -> QWidget:
        return self._pages.currentWidget()

    def show_page(self, page: QWidget) -> None:
        self._pages.setCurrentWidget(page)
        self._buttons[self._pages.currentIndex()].setChecked(True)

    def set_status(self, page: QWidget, status: str) -> None:
        number = self._pages.indexOf(page)
        self._buttons[number].setText(f"{self._names[number]}\n{status}")
        self._share()

    def _share(self) -> None:
        """Gi fanene plass etter teksten, for fire like brede er for smale til de lengste navnene."""
        for number, button in enumerate(self._buttons):
            lines = button.text().split("\n")
            self._row.setStretch(number, max(button.fontMetrics().horizontalAdvance(line) for line in lines) + PADDING)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._share()

    def set_available(self, page: QWidget, on: bool) -> None:
        """Skjul en fane som ikke gjelder for filen."""
        self._buttons[self._pages.indexOf(page)].setVisible(on)
        if not on and self.current is page:
            others = [self._pages.widget(i) for i in range(self._pages.count()) if self._pages.widget(i) is not page]
            self.show_page(others[0])


class Fold(QWidget):
    """Innstillinger på én linje, som viser hva som gjelder nå. Et klikk åpner dem."""

    opened = pyqtSignal()

    def __init__(self, title: str, content: QWidget, inside: bool = True):
        """Med ``inside=False`` ligger innholdet et annet sted, og linjen bare viser og skjuler det."""
        super().__init__()
        self._content = content
        self.header = QToolButton()
        self.header.setObjectName("fold")
        self.header.setCheckable(True)
        self.header.setAccessibleName(title)
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.header.setFixedHeight(32)
        self.header.toggled.connect(self._toggled)
        self._title = title
        self._summary = ElidedLabel()
        self._arrow = QLabel()
        name = _label("heading", title)
        row = QHBoxLayout(self.header)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(name)
        row.addWidget(self._summary, 1)
        row.addWidget(self._arrow)
        for label in (name, self._summary, self._arrow):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.header)
        if inside:
            layout.addWidget(content)
        content.hide()

    def set_summary(self, text: str, active: bool) -> None:
        """Hva som er valgt. ``active`` framhever det, så det ikke blir glemt."""
        self._summary.setObjectName("active" if active else "muted")
        self._summary.setText(text)
        self._summary.setToolTip(text)
        self.header.setToolTip(f"{self._title}: {text}")
        self._summary.style().unpolish(self._summary)
        self._summary.style().polish(self._summary)

    @property
    def summary(self) -> str:
        return self._summary.text()

    def set_icons(self, closed: QIcon, opened: QIcon) -> None:
        self._icons = (closed, opened)
        self._show_arrow()

    def close_content(self) -> None:
        self.header.setChecked(False)

    def _toggled(self, on: bool) -> None:
        self._content.setVisible(on)
        self._show_arrow()
        if on:
            self.opened.emit()

    def _show_arrow(self) -> None:
        self._arrow.setPixmap(self._icons[self.header.isChecked()].pixmap(QSize(16, 16)))


class ElidedLabel(QLabel):
    """Høyrestilt tekst som forkortes når den ikke får plass."""

    def minimumSizeHint(self) -> QSize:
        return QSize(20, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        painter.end()


class LegendBox(QFrame):
    """Tegnforklaringen oppå kartet, ved siden av knappene."""

    def __init__(self, canvas, buttons: QWidget, legend: Legend):
        super().__init__(canvas)
        self.setObjectName("legendbox")
        self._buttons, self._legend = buttons, legend
        legend.setFixedWidth(190)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(_label("heading", "Tegnforklaring"))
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
