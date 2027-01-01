"""«Søk»: feltet øverst i kartet som finner en funksjon etter navnet, og bruker den."""

from __future__ import annotations

import re
from collections import Counter

from qgis.PyQt.QtCore import QEvent, QPoint, QSize, Qt
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..keys import key_text
from ..module import Function

WIDTH, ROWS, ROW = 460, 9, 30
"""Bredden, antall rader som synes, og høyden på en rad."""


def rank(query: str, name: str, extra: str) -> int | None:
    """Hvor godt funksjonen svarer til søket: 0 er best, og None er ikke noe treff.

    ``extra`` er det den også kan finnes med, som modulen, forklaringen og tasten. Hvert ord i søket
    må stå i begynnelsen av et ord, eller være minst tre bokstaver inne i navnet.
    """
    query = " ".join(query.lower().split())
    if not query:
        return 0
    name = name.lower()
    if name.startswith(query):
        return 0
    parts, named = query.split(), re.findall(r"\w+", name)

    def found(part: str, words: list[str]) -> bool:
        return any(word.startswith(part) for word in words)

    if all(found(part, named) or len(part) > 2 and part in name for part in parts):
        return 1
    words = [*named, *re.findall(r"\w+", extra.lower()), *extra.lower().split()]
    return 2 if all(found(part, words) for part in parts) else None


class Row(QWidget):
    """Navnet på funksjonen, modulen den står i, og hurtigtasten."""

    def __init__(self, name: str, module: str, function: Function):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(8)
        action = function.action
        self.name = QLabel(f"{name} (på)" if action.isCheckable() and action.isChecked() else name)
        self.name.setObjectName("name")
        layout.addWidget(self.name, 1)
        for text, style in ((module, "muted"), (key_text(action), "key")):
            label = QLabel(text)
            label.setObjectName(style)
            layout.addWidget(label)
        self.name.setEnabled(action.isEnabled())


class FunctionSearch(QFrame):
    """Et vindu uten ramme over kartet. Det lukkes med Esc, eller med et klikk utenfor."""

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("command")
        self._functions: list[tuple[str, str, Function]] = []
        self.shown: list[tuple[str, str, Function]] = []
        """Treffene, med navnet og modulen."""

        self.field = QLineEdit()
        self.field.setObjectName("find")
        self.field.setPlaceholderText("Søk etter en funksjon")
        self.field.setAccessibleName("Søk etter en funksjon")
        self.field.textChanged.connect(self._fill)
        self.field.installEventFilter(self)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self._run(self.list.row(item)))
        self._nothing = QLabel("Ingen funksjoner heter dette.")
        self._nothing.setObjectName("muted")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(self.field)
        layout.addWidget(self.list)
        layout.addWidget(self._nothing)

    def open(self, functions: list[tuple[str, Function]], over: QWidget) -> None:
        """Vis feltet midt øverst over ``over``, tomt og klart til å skrive i."""
        functions = [(module, function) for module, function in functions if function.action.isVisible()]
        count = Counter(function.action.text() for _, function in functions)
        # To med samme navn, som «Begynn på nytt», skilles av forklaringen.
        self._functions = [
            (function.action.text() if count[function.action.text()] == 1 else _hint(function), module, function)
            for module, function in functions
        ]
        self.field.blockSignals(True)
        self.field.clear()
        self.field.blockSignals(False)
        self._fill()
        width = min(WIDTH, over.width() - 16)
        self.setFixedWidth(width)
        self.move(over.mapToGlobal(QPoint((over.width() - width) // 2, 12)))
        self.show()
        self.field.setFocus()

    def _fill(self, _text: str = "") -> None:
        query = self.field.text()
        found = []
        for name, module, function in self._functions:
            extra = f"{module} {_hint(function)} {function.words} {key_text(function.action)}"
            score = rank(query, name, extra)
            if score is not None:
                found.append((score, (name, module, function)))
        # Det som kan brukes nå, står foran det som ikke kan det.
        found.sort(key=lambda pair: (not pair[1][2].action.isEnabled(), pair[0]))
        self.shown = [entry for _, entry in found]
        self.list.clear()
        for name, module, function in self.shown:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, ROW))
            item.setToolTip(function.action.toolTip())
            self.list.addItem(item)
            self.list.setItemWidget(item, Row(name, module, function))
        if self.shown:
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(self.shown))
        self.list.setFixedHeight(min(len(self.shown), ROWS) * ROW + 4)
        self._nothing.setVisible(not self.shown)
        self.layout().activate()
        self.resize(self.width(), self.layout().sizeHint().height())

    def _run(self, row: int) -> None:
        if not 0 <= row < len(self.shown):
            return
        action = self.shown[row][2].action
        if action.isEnabled():
            self.close()
            action.trigger()

    def eventFilter(self, watched, event) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        key, keys = event.key(), Qt.Key
        steps = {keys.Key_Down: 1, keys.Key_Up: -1, keys.Key_PageDown: ROWS, keys.Key_PageUp: -ROWS}
        if key in steps:
            if self.shown:
                self.list.setCurrentRow(max(0, min(len(self.shown) - 1, self.list.currentRow() + steps[key])))
        elif key in (keys.Key_Return, keys.Key_Enter):
            self._run(self.list.currentRow())
        elif key == keys.Key_Escape:
            self.close()
        else:
            return False
        return True


def _hint(function: Function) -> str:
    """Forklaringen uten hurtigtasten bak."""
    return re.sub(r" \([^()]*\)$", "", function.action.toolTip()) or function.action.text()
