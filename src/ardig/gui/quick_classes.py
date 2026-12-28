"""Hurtigklasser: hele klassen til en flate med én tast.

Spesifikasjonen har klassene ARDig starter med, og brukeren kan bytte dem ut.
Bare det brukeren har endret lagres, for hver spesifikasjon.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSize, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..rules import AllowedCombinations, Specification
from .panels import PROPERTIES, ColumnList, swatch
from .properties_panel import PropertyEditor
from .style import AREA_TYPES

SETTING = "ardig/hurtigklasser"
COUNT = 9
SMALL = QSize(14, 14)
NUMBER = Qt.ItemDataRole.UserRole

Class = tuple[str, ...]
"""En verdi for hver av egenskapene i regelen, i samme rekkefølge."""


def class_name(rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], values: Class) -> str:
    """Navnene på verdiene. Koder som betyr at egenskapen ikke gjelder, er utelatt."""
    names = list(filter(None, (_value_name(name, value, codes) for name, value in zip(rule.properties, values))))
    return ", ".join([*names[:1], *map(str.lower, names[1:])])


def short_names(rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], classes: Sequence[Class]) -> list[str]:
    """Det som skiller klassene fra hverandre: arealtypen, eller treslaget når flere har samme arealtype."""
    names = []
    for values in classes:
        alike = [other for other in classes if other[0] == values[0]]
        differs = [i for i in range(1, len(values)) if len({other[i] for other in alike}) > 1]
        shown = {name: values[i] for i, name in enumerate(rule.properties) if i in differs}
        if "ARTRESLAG" not in shown:
            shown = {rule.properties[0]: values[0]} | shown
        text = ", ".join(filter(None, (_value_name(name, value, codes) for name, value in shown.items())))
        names.append(text.removesuffix(" jord"))
    return [name if names.count(name) == 1 else class_name(rule, codes, c) for name, c in zip(names, classes)]


def _value_name(name: str, value: str, codes: Mapping[str, Mapping[str, str]]) -> str:
    """Navnet på verdien, eller tomt for en kode som betyr at egenskapen ikke gjelder."""
    if name in PROPERTIES and value not in PROPERTIES[name][1]:
        return ""
    return codes.get(name, {}).get(value, value)


class QuickClasses(QWidget):
    """Listen i sidepanelet. Et klikk gir de valgte flatene klassen."""

    chosen = pyqtSignal(int)
    """Nummeret på klassen, fra 1."""

    def __init__(self):
        super().__init__()
        self.rule: AllowedCombinations | None = None
        self._codes: Mapping[str, Mapping[str, str]] = {}
        self._name = ""
        self.classes: dict[int, Class] = {}
        title = QLabel("Hurtigklasser")
        title.setObjectName("heading")
        self._header = QHBoxLayout()
        self._header.setSpacing(2)
        self._header.addWidget(title, 1)
        self.list = ColumnList()
        self.list.setObjectName("quick")
        self.list.setIconSize(SMALL)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self.chosen.emit(item.data(NUMBER)))
        self._empty = QLabel("Ingen klasser. Trykk på blyanten for å lage dem.")
        self._empty.setObjectName("muted")
        self._empty.setWordWrap(True)
        self._keys: dict[int, str] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(self._header)
        layout.addWidget(self.list)
        layout.addWidget(self._empty)

    def add_button(self, action) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        self._header.addWidget(button)

    def open(self, specification: Specification | None) -> None:
        """Hent klassene som hører til spesifikasjonen."""
        rules = specification.rules if specification else ()
        self.rule = next((rule for rule in rules if isinstance(rule, AllowedCombinations)), None)
        self._codes = specification.codes if specification else {}
        self._name = specification.name if specification else ""
        self.classes = self.standard | self._load() if self.rule else {}
        self.classes = {number: values for number, values in self.classes.items() if values}
        self._fill()

    @property
    def standard(self) -> dict[int, Class]:
        return dict(enumerate(self.rule.quick[:COUNT], 1)) if self.rule else {}

    def name(self, values: Class) -> str:
        return class_name(self.rule, self._codes, values)

    def show_keys(self, keys: Mapping[int, str]) -> None:
        """Tastene som hører til numrene, slik de skal stå i listen."""
        self._keys = dict(keys)
        self._fill()

    def save(self, classes: Mapping[int, Class]) -> None:
        self.classes = dict(sorted(classes.items()))
        # En klasse brukeren har fjernet lagres som tom, ellers kommer standarden tilbake.
        changed = {
            str(number): list(classes.get(number, ()))
            for number in range(1, COUNT + 1)
            if classes.get(number) != self.standard.get(number)
        }
        QgsSettings().setValue(SETTING, json.dumps(_saved() | {self._name: changed}))
        self._fill()

    def _load(self) -> dict[int, Class]:
        """Det brukeren har endret. Klasser som ikke lenger er lovlige hoppes over."""
        saved = _saved().get(self._name)
        found = {}
        for key, values in saved.items() if isinstance(saved, dict) else ():
            if key not in map(str, range(1, COUNT + 1)) or not isinstance(values, list):
                continue
            if not values or tuple(values) in self.rule.allowed:
                found[int(key)] = tuple(values)
        return found

    def _fill(self) -> None:
        self.list.clear()
        classes = sorted(self.classes.items())
        names = short_names(self.rule, self._codes, [values for _, values in classes]) if classes else []
        for (number, values), name in zip(classes, names):
            item = _item(self.rule, values, name, self.devicePixelRatioF(), SMALL)
            key = self._keys.get(number, "")
            item.setText(f"{key}  {item.text()}" if key else item.text())
            item.setToolTip(self.name(values))
            item.setData(NUMBER, number)
            self.list.addItem(item)
        self.list.setVisible(bool(self.classes))
        self._empty.setVisible(not self.classes)

    def edit(self, selected: Class | None, parent: QWidget) -> QuickClassDialog:
        return QuickClassDialog(self, selected, parent)


class QuickClassDialog(QDialog):
    """Velg en plass i listen, og hvilken klasse den skal ha."""

    def __init__(self, panel: QuickClasses, selected: Class | None, parent: QWidget | None = None):
        super().__init__(parent)
        self._panel, self._selected = panel, selected
        self.classes = dict(panel.classes)
        self.setObjectName("shortcuts")
        self.setWindowTitle("Hurtigklasser")
        about = QLabel("Velg en plass, og hvilken klasse den skal ha. Tastene endrer du under «Hurtigtaster».")
        about.setObjectName("muted")
        about.setWordWrap(True)
        self.list = QListWidget()
        self.list.setIconSize(QSize(22, 16))
        self.list.currentRowChanged.connect(self._show)
        self.editor = PropertyEditor()
        self.editor.chosen.connect(self._change)

        roles = QDialogButtonBox.ButtonRole
        actions = QDialogButtonBox()
        self.use_button = actions.addButton("Bruk klassen til den valgte flaten", roles.ActionRole)
        self.use_button.clicked.connect(lambda: self._set(self._selected))
        self.use_button.setEnabled(selected is not None)
        self.clear_button = actions.addButton("Tøm plassen", roles.ActionRole)
        self.clear_button.clicked.connect(lambda: self._set(None))
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton("Lagre", roles.AcceptRole)
        buttons.addButton("Avbryt", roles.RejectRole)
        self.reset_button = buttons.addButton("Bruk standard for alle", roles.ResetRole)
        self.reset_button.clicked.connect(self._reset)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        for widget in (about, self.list, self.editor, actions, buttons):
            layout.addWidget(widget)
        self.resize(460, 560)
        self._fill(0)

    def accept(self) -> None:
        self._panel.save(self.classes)
        super().accept()

    @property
    def number(self) -> int:
        return self.list.currentRow() + 1

    def _fill(self, row: int) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for number in range(1, COUNT + 1):
            values = self.classes.get(number)
            text = f"{number}  {self._panel.name(values) if values else 'Ingen'}"
            self.list.addItem(_item(self._panel.rule, values, text, self.devicePixelRatioF()))
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self._show()

    def _show(self, _row: int = 0) -> None:
        rule = self._panel.rule
        values: Sequence[str | None] = self.classes.get(self.number) or [None] * len(rule.properties)
        self.clear_button.setEnabled(self.number in self.classes)
        self.editor.edit(rule, self._panel._codes, [list(values)])

    def _change(self, values: list[dict[str, str]]) -> None:
        names = self._panel.rule.properties
        old = dict(zip(names, self.classes.get(self.number, ())))
        self._set(tuple((old | values[0])[name] for name in names))

    def _set(self, values: Class | None) -> None:
        self.classes.pop(self.number, None)
        if values:
            self.classes[self.number] = values
        self._fill(self.list.currentRow())

    def _reset(self) -> None:
        self.classes = self._panel.standard
        self._fill(self.list.currentRow())


def _item(rule: AllowedCombinations, values: Class | None, text: str, ratio: float, size: QSize = QSize(22, 16)) -> QListWidgetItem:
    item = QListWidgetItem(text)
    code = dict(zip(rule.properties, values or ())).get("ARTYPE")
    if code in AREA_TYPES:
        item.setData(Qt.ItemDataRole.DecorationRole, swatch(code, ratio, size))
    return item


def _saved() -> dict:
    try:
        saved = json.loads(QgsSettings().value(SETTING, "{}"))
    except (TypeError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}
