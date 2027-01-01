"""Panelet «Egenskaper»: flaten som er valgt eller under pekeren, og det som settes på alt som endres."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

from qgis.PyQt.QtCore import QEvent, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...rules import coded
from ..common import ElidedLabel, named_label
from ..view.panels import PROPERTIES, swatch
from ..view.style import AREA_TYPES, area_text
from .properties_panel import DetailEditor, OptionalEditor, OtherProperties, PropertyEditor

HEIGHT, EDITOR_HEIGHT = 204, 280
TITLE_HEIGHT = 40
LEAST = 60
"""Høyden innholdet kan krympe til før vinduet må bli høyere."""
HINT = "Pek på en flate i kartet for å se areal og egenskaper. Klikk på den for å endre, og hold Ctrl for å velge flere. Shift og dra velger med boks."


def area_type(code: str) -> str:
    """Koden til arealtypen med navnet bak."""
    return coded(code, AREA_TYPES[code][0] if code in AREA_TYPES else None)


Changes = list[tuple[int, str, Decimal, Decimal]]
"""Flatene som endres: nummer, arealtype, areal før og areal etter."""


def _change_rows(changes: Changes) -> list[tuple[str, str]]:
    rows = []
    for _, code, before, after in changes[:4]:
        sign = "+" if after >= before else "−"
        name = area_type(code)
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
        self.details = DetailEditor()
        self.details.hide()
        self.optional = OptionalEditor()
        self.optional.hide()
        self.text = self.optional.text
        self.others = OtherProperties()
        self.others.hide()
        self._swatch = QLabel()
        self._kind = named_label("kind")
        self._serial = named_label("muted")
        self._area = named_label("area")
        self._hint = named_label("hint", HINT)
        self._hint.setWordWrap(True)
        self._remark = named_label("remark")
        self._remark.setWordWrap(True)
        self._rows = [(named_label("muted"), QLabel()) for _ in range(4)]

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
        layout.addWidget(self.optional)
        layout.addWidget(self.others)
        layout.addWidget(self._remark)
        layout.addStretch(1)
        self.clear()

    def clear(self, hint: str = "") -> None:
        self._hint.setText(hint or HINT)
        for widget in (self._swatch, self._kind, self._serial, self._area, self._remark):
            widget.hide()
        self._fill([])
        self.editor.hide()
        self.details.hide()
        self.optional.hide()
        self.others.hide()
        self._hint.show()

    def set_editing(self, on: bool, boundary: bool = False) -> None:
        """Gi plass til feltene så lenge en flate eller grense er valgt."""
        rows = self.details.room + self.optional.room + self.others.room
        self.setFixedHeight((TITLE_HEIGHT if boundary else EDITOR_HEIGHT if on else HEIGHT) + rows)

    def _show_details(self) -> None:
        self.details.setVisible(bool(self.details.fields))
        self.optional.setVisible(self.optional.used)
        self.others.setVisible(self.others.used)

    def commit(self) -> None:
        """Skriv det brukeren holder på med i feltene."""
        self.details.commit()
        self.optional.commit()
        self.others.commit()

    def show_surface(
        self,
        serial: int,
        values: dict[str, str],
        area: Decimal | None,
        remarks: list[str],
        editing: bool = False,
        formed: bool = True,
        text: tuple[str, str] = ("", ""),
        codes: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        """``text`` er navnet på friteksten, og innholdet. ``codes`` er navnene på kodene."""
        code = values.get("ARTYPE") or ""
        self._hint.hide()
        self._swatch.setPixmap(swatch(code, self.devicePixelRatioF()))
        self._swatch.show()
        self._title(area_type(code) or "Ukjent arealtype", f"{'Flate' if formed else 'Punkt'} {serial}")
        self._area.setText(area_text(area) if area is not None else "Uten areal" if formed else "Ikke dannet")
        self._area.show()
        rows = [
            (label, coded(values[key], (codes or {}).get(key, names).get(values[key])))
            for key, (label, names) in PROPERTIES.items()
            if values.get(key)
        ]
        if text[1]:
            rows.append((text[0], self._short(text[1])))
        self._fill([] if editing else rows)
        self.editor.setVisible(editing)
        self._show_details()
        self._show_remarks(remarks)

    def _short(self, text: str) -> str:
        return self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 170)

    def show_selection(self, count: int, area: Decimal | None, with_remarks: int, editing: bool, curves: int = 0) -> None:
        """Flere objekter som er valgt samtidig, med samlet areal. None når flatene ikke er dannet."""
        for widget in (self._hint, self._swatch):
            widget.hide()
        parts = [f"{count} {'flate' if count == 1 else 'flater'}"] if count else []
        parts += [f"{curves} {'grense' if curves == 1 else 'grenser'}"] if curves else []
        self._title(f"{' og '.join(parts)} er valgt", "")
        self._area.setText("Ikke dannet" if area is None else area_text(area))
        self._area.setVisible(bool(count))
        self._fill([])
        self.editor.setVisible(editing)
        self._show_details()
        self._show_remarks([f"{with_remarks} av dem har merknader"] if with_remarks else [])

    def show_object(self, which: str, name: str, text: tuple[str, str] = ("", "")) -> None:
        """En grense, eller et punkt uten arealtype. ``text`` er navnet på friteksten, og innholdet."""
        for widget in (self._hint, self._swatch, self._area, self.editor):
            widget.hide()
        self._title(name, which)
        # Er noe valgt, står teksten i feltet.
        self._fill([(text[0], self._short(text[1]))] if text[1] and not self.others.used else [])
        self._show_details()
        self._show_remarks([])

    def show_change(self, changes: Changes, remarks: list[str]) -> None:
        self._hint.hide()
        self._swatch.hide()
        self._area.hide()
        self.editor.hide()
        self.details.hide()
        self.optional.hide()
        self.others.hide()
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
        for widget in (self._hint, self._swatch, self._area, self.editor, self.details, self.optional, self.others):
            widget.hide()
        self._title(title, "")
        self._fill(rows)
        self._show_remarks(remarks)

    def show_merge(self, area: Decimal, kept: str, remarks: list[str]) -> None:
        """Arealet når naboen under pekeren blir med, og arealtypen flaten beholder."""
        for widget in (self._hint, self._swatch, self.editor, self.details, self.optional, self.others):
            widget.hide()
        self._title("Areal etter sammenslåing", "")
        self._area.setText(area_text(area))
        self._area.show()
        self._fill([("Beholder", kept)])
        self._show_remarks(remarks)

    def show_rejected(self, reason: str) -> None:
        """Ingen arealer, for punktet kan ikke slippes her."""
        for widget in (self._hint, self._swatch, self._area, self.editor, self.details, self.optional, self.others):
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
    """Innholdet i full høyde når det er plass. I et lavt panel krymper det og kan rulles."""

    def __init__(self, content: QWidget):
        super().__init__()
        content.setObjectName("sidebody")
        self.setWidget(content)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content.installEventFilter(self)
        self._fit()

    def _fit(self) -> None:
        self.setMinimumHeight(min(self._full, LEAST))
        self.setMaximumHeight(self._full)
        self.updateGeometry()

    @property
    def _full(self) -> int:
        content = self.widget()
        return max(content.heightForWidth(content.width()), content.minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        return QSize(super().sizeHint().width(), self._full)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.widget() and event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            self._fit()
        return False


class PropertiesPanel(QWidget):
    """Flaten som er valgt, og under den det som settes på alt som endres. Linjen for det siste skal alltid synes."""

    def __init__(self, surface: SurfacePanel, fold: Fold, registration: QWidget):
        super().__init__()
        top = QWidget()
        self._top = QVBoxLayout(top)
        self._top.setContentsMargins(14, 8, 14, 8)
        self._top.setSpacing(10)
        self._form: list[QWidget] = []
        self._top.addWidget(surface)
        self._top.addStretch(1)
        scroll = self._scroll = QScrollArea()
        top.setObjectName("sidebody")
        scroll.setWidget(top)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(LEAST)
        below = QVBoxLayout()
        below.setContentsMargins(14, 0, 14, 6)
        below.setSpacing(4)
        below.addWidget(_rule())
        below.addWidget(fold)
        self._defaults = Shrinking(registration)
        self._defaults.hide()
        fold.header.toggled.connect(self._defaults.setVisible)
        below.addWidget(self._defaults)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(scroll, 1)
        layout.addLayout(below)

    def add_form(self, form: QWidget) -> None:
        """Legg skjemaet for pluginene under flaten."""
        self._form = [_rule(), form]
        for place, widget in enumerate(self._form, 1):
            self._top.insertWidget(place, widget)

    def show_form(self, on: bool) -> None:
        for widget in self._form:
            widget.setVisible(on)
        if on:
            # Skjemaet får plassen sin først når Qt har regnet ut høyden.
            QTimer.singleShot(0, lambda: self._scroll.ensureWidgetVisible(self._form[1], 0, 10))


def _rule() -> QLabel:
    rule = named_label("rule")
    rule.setFixedHeight(1)
    return rule


class Fold(QWidget):
    """Innstillinger på én linje, som viser hva som gjelder nå. Et klikk åpner dem."""

    def __init__(self, title: str, content: QWidget):
        """Innholdet ligger et annet sted, og linjen viser og skjuler det."""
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
        name = named_label("heading", title)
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

    def _toggled(self, on: bool) -> None:
        self._content.setVisible(on)
        self._show_arrow()

    def _show_arrow(self) -> None:
        self._arrow.setPixmap(self._icons[self.header.isChecked()].pixmap(QSize(16, 16)))
