"""Et skjema for et verktøy, laget av parameterne det har meldt inn."""

from __future__ import annotations

import shlex
from typing import Any

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ..extensions import Parameter, Tool

PICK_HINTS = {
    "flate": "Klikk på flaten i kartet",
    "kurve": "Klikk på grensen i kartet",
    "sted": "Klikk på stedet i kartet",
    "linje": "Klikk ut linjen i kartet. Høyreklikk eller Enter avslutter",
    "ny grense": "Klikk ut den nye grensen over den gamle. Høyreklikk eller Enter bruker den, og Backspace angrer siste punkt",
}


class ToolForm(QWidget):
    run = pyqtSignal(dict)
    """Verdiene, når alle kan leses."""
    pick = pyqtSignal(str, object)
    """Feltet som skal hentes i kartet, og hva slags. Uten et felt er siste verdi None."""
    edited = pyqtSignal(str)
    """Feltet brukeren har skrevet i selv."""
    closed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.tool: Tool | None = None
        self.fields: dict[str, QLineEdit] = {}
        self._waiting: str | None = None
        self._title = _text("")
        self._title.setObjectName("heading")
        self._rows = QVBoxLayout()
        self._rows.setSpacing(4)
        self._hint = _text("hint")
        self._result = _text("remark")
        self.start = QPushButton("Kjør")
        self.start.clicked.connect(self.submit)
        self.stop = QPushButton("Lukk")
        self.stop.clicked.connect(self.closed)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start, 1)
        buttons.addWidget(self.stop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._title)
        layout.addLayout(self._rows)
        layout.addWidget(self._hint)
        layout.addWidget(self._result)
        layout.addLayout(buttons)

    def open(self, tool: Tool) -> None:
        self.tool, self.fields, self._waiting = tool, {}, None
        self._title.setText(capital(tool.help))
        while item := self._rows.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        for parameter in tool.parameters:
            label = _text("muted")
            label.setText(capital(parameter.help))
            field = QLineEdit()
            field.setPlaceholderText(" ".join(parameter.labels))
            field.textEdited.connect(lambda _text, name=parameter.name: self._typed(name))
            field.returnPressed.connect(self.submit)
            label.setBuddy(field)
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(field, 1)
            if parameter.pick:
                button = QPushButton("Hent")
                button.setToolTip(PICK_HINTS[parameter.pick])
                button.clicked.connect(lambda _checked, name=parameter.name: self._ask(name))
                line.addWidget(button)
            self._rows.addWidget(label)
            self._rows.addWidget(row)
            self.fields[parameter.name] = field
        self.show_result("")
        self.ask_next()

    def fill(self, values: list, done: bool) -> None:
        """Verdiene fra kartet, til feltet som venter på dem."""
        if self._waiting is None:
            return
        self.set(self._waiting, values)
        if done:
            self.ask_next()

    def set(self, name: str, values: list) -> None:
        self.fields[name].setText(" ".join(f"{v:.3f}" if isinstance(v, float) else str(v) for v in values))

    def again(self) -> None:
        """Tøm det som er hentet i kartet, så verktøyet kan brukes på nytt. Andre verdier blir stående."""
        for parameter in self.tool.parameters:
            if parameter.pick:
                self.fields[parameter.name].clear()
        self.ask_next()

    def show_result(self, text: str) -> None:
        self._result.setText(text)
        self._result.setVisible(bool(text))

    def ask_next(self) -> None:
        """Be om det første feltet som er tomt og kan hentes i kartet."""
        empty = (p.name for p in self.tool.parameters if p.pick and not self.fields[p.name].text())
        self._ask(next(empty, None))

    def values(self) -> dict[str, Any]:
        """Verdiene slik de står nå. Gir feilen fra typen når en av dem ikke kan leses."""
        return {p.name: parse(p, self.fields[p.name].text()) for p in self.tool.parameters}

    def submit(self) -> None:
        values = {}
        for parameter in self.tool.parameters:
            try:
                values[parameter.name] = parse(parameter, self.fields[parameter.name].text())
            except Exception as error:  # typen kommer fra utvidelsen, og kan feile på alle måter
                self.show_result(f"{capital(parameter.help)}: {error}")
                self.fields[parameter.name].setFocus()
                return
        self.show_result("")
        self.run.emit(values)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)

    def _typed(self, name: str) -> None:
        self.edited.emit(name)
        if name == self._waiting:
            self._ask(None)

    def _ask(self, name: str | None) -> None:
        self._waiting = name
        kind = next((p.pick for p in self.tool.parameters if p.name == name), None)
        self._hint.setText(PICK_HINTS[kind] if kind else "Trykk «Kjør» eller Enter")
        self.pick.emit(name or "", kind)


def parse(parameter: Parameter, text: str) -> Any:
    """Verdien slik verktøyet vil ha den, på samme måte som fra kommandolinjen."""
    text = text.strip()
    if not text:
        raise ValueError("mangler")
    if parameter.count == 1:
        return parameter.type(text)
    values = [parameter.type(part) for part in shlex.split(text)]
    if parameter.count not in (None, len(values)):
        raise ValueError(f"skal ha {parameter.count} verdier")
    return values


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _text(name: str) -> QLabel:
    label = QLabel()
    label.setObjectName(name)
    label.setWordWrap(True)
    return label
