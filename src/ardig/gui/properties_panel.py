"""Nedtrekkslister for egenskapene til flatene som er valgt.

Listene viser bare verdier som er lovlige sammen med dem over. Når en verdi
endres, beholdes de andre hvis de fortsatt er lovlige. Ingenting endres i
dokumentet før alle verdiene er på plass.

Er flere flater valgt, gjelder et valg alle. En egenskap lenger ned beholdes på
hver flate der den fortsatt er lovlig, så flatene kan ha ulike verdier.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QComboBox, QGridLayout, QLabel, QLineEdit, QWidget

from ..details import CODE, DATE, NUMBER, kind_of, leaf, shown
from ..rules import AllowedCombinations, Specification

TITLES = {"ARTYPE": "Arealtype", "ARTRESLAG": "Treslag", "ARSKOGBON": "Bonitet", "ARGRUNNF": "Grunnforhold"}
DETAIL_TITLES = {
    "KLASSIFISERINGSMETODE": "Metode",
    "ARAVGRTYPE": "Avgrensning",
    "DATAFANGSTDATO": "Datafangst",
    "VERIFISERINGSDATO": "Verifisert",
    "DATAFANGSTMETODE": "Målemetode",
}
LABEL_WIDTH = 84
"""Så listene for klassen og feltene under står rett under hverandre."""
MISSING = "Mangler"


def with_code(name: str | None, code: str) -> str:
    """Navnet med koden bak, som «Innmarksbeite (23)». Bare koden når den ikke har noe navn."""
    return f"{name} ({code})" if name else code


class Choice(QComboBox):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre egenskaper.
        event.ignore()


class TextField(QLineEdit):
    """Friteksten på flatene som er valgt. Den er skrevet når feltet forlates, og Esc angrer den."""

    written = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren er ferdig i feltet, og tastene skal virke i kartet igjen."""

    def __init__(self):
        super().__init__()
        self.setObjectName("compact")
        self._shown: tuple[object, list[str]] = (None, [])
        self.returnPressed.connect(self._finish)

    def show_texts(self, key: object, texts: list[str], hint: str) -> None:
        """Vis teksten til hver av flatene. Det brukeren holder på å skrive på de samme flatene, blir stående."""
        found = set(texts)
        self.setPlaceholderText("Flere verdier" if len(found) > 1 else hint)
        if self.isModified() and self._shown == (key, texts):
            return
        self._shown = key, texts
        self.setText(found.pop() if len(found) == 1 else "")
        self.setCursorPosition(0)

    @property
    def old(self) -> str:
        """Teksten før endringen, når den er lik på alle flatene."""
        found = set(self._shown[1])
        return found.pop() if len(found) == 1 else ""

    def commit(self) -> None:
        """Send teksten hvis brukeren har endret den."""
        if self.isModified():
            self.setModified(False)
            self.written.emit(self.text())

    def _finish(self) -> None:
        self.commit()
        self.left.emit()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:  # Høyreklikkmenyen
            self.commit()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.setModified(False)
            self.setText(self.old)
            self.left.emit()
        else:
            super().keyPressEvent(event)


class PropertyEditor(QWidget):
    chosen = pyqtSignal(object)
    """Nye verdier for egenskapene som er endret, når alle er valgt. Én ``dict`` for hver flate."""

    def __init__(self):
        super().__init__()
        self._rule: AllowedCombinations | None = None
        self._codes: Mapping[str, Mapping[str, str]] = {}
        self._old: list[list[str]] = []
        self._values: list[list[str | None]] = []
        self.choices: dict[str, Choice] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._grid.setColumnMinimumWidth(0, LABEL_WIDTH)
        self.text: TextField | None = None
        self._text_label = QLabel()
        self._text_label.setObjectName("muted")

    def add_text(self) -> TextField:
        """Legg til et felt for fritekst under listene."""
        self.text = TextField()
        self._text_label.setBuddy(self.text)
        self.show_text("")
        return self.text

    def show_text(self, title: str) -> None:
        """Vis feltet med denne ledeteksten, eller skjul det når spesifikasjonen ikke har fritekst."""
        self._text_label.setText(title)
        for widget in (self._text_label, self.text):
            widget.setVisible(bool(title))

    def edit(self, rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], values: list[list[str]]) -> None:
        """Vis verdiene til hver av flatene. Halvferdige valg fra før forkastes."""
        if rule is not self._rule:
            self._build(rule)
        self._rule, self._codes, self._old = rule, codes, values
        self._values = list(values)
        self._refresh()

    def _build(self, rule: AllowedCombinations) -> None:
        while item := self._grid.takeAt(0):
            if item.widget() not in (self.text, self._text_label):
                item.widget().deleteLater()
        self.choices = {}
        for row, name in enumerate(rule.properties):
            label = QLabel(TITLES.get(name, name.capitalize()))
            label.setObjectName("muted")
            choice = Choice()
            choice.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            choice.setMinimumWidth(60)
            choice.activated.connect(lambda _index, row=row: self._activated(row))
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice
        if self.text:
            self._grid.addWidget(self._text_label, len(rule.properties), 0)
            self._grid.addWidget(self.text, len(rule.properties), 1)

    def _refresh(self) -> None:
        for row, (name, choice) in enumerate(self.choices.items()):
            found = {values[row] for values in self._values}
            value = found.pop() if len(found) == 1 else None
            choice.clear()
            options = self._options(row)
            choice.setEnabled(len(options) > 1 or (bool(options) and value not in options))
            for option in options:
                choice.addItem(self._name(name, option), option)
            if value in options:
                choice.setCurrentIndex(options.index(value))
            else:
                # Tom, eller en verdi som finnes i filen uten å være lovlig her.
                missing = "Flere verdier" if found and None not in found else "Velg …"
                choice.setPlaceholderText(f"{self._name(name, value)}, ikke lovlig" if value else missing)
                choice.setCurrentIndex(-1)

    def _options(self, row: int) -> list[str]:
        """Verdiene som er lovlige på alle flatene, med det som er valgt over."""
        above = {tuple(values[:row]) for values in self._values}
        if any(None in before for before in above):
            return []
        return sorted(set.intersection(*(set(self._rule.options(before)) for before in above)))

    def _activated(self, row: int) -> None:
        value = list(self.choices.values())[row].currentData()
        self._values = [
            self._rule.complete([*values[:row], value], old) for values, old in zip(self._values, self._old)
        ]
        self._refresh()
        if any(None in values for values in self._values):
            return
        new = [
            {name: value for name, value, before in zip(self.choices, values, old) if value != before}
            for values, old in zip(self._values, self._old)
        ]
        if any(new):
            self.chosen.emit(new)

    def _name(self, name: str, value: str) -> str:
        return with_code(self._codes.get(name, {}).get(value), value)


class DetailEditor(QWidget):
    """Resten av de påkrevde egenskapene til flatene eller grensen som er valgt. Hver av dem endres for seg."""

    chosen = pyqtSignal(str, str)
    """Navnet på egenskapen, og det brukeren valgte eller skrev."""
    left = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._shown: tuple[object, tuple[str, ...]] = (None, ())
        self.fields: dict[str, Choice | TextField] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._grid.setColumnMinimumWidth(0, LABEL_WIDTH)

    def edit(
        self, specification: Specification | None, names: tuple[str, ...], key: object, values: list[list[str]]
    ) -> None:
        """Vis egenskapene. ``values`` har verdiene til hvert objekt, og ``key`` sier hvilke objekter det er."""
        if (specification, names) != self._shown:
            self._build(specification, names)
        for column, (name, field) in enumerate(self.fields.items()):
            found = [row[column] for row in values]
            if isinstance(field, TextField):
                kind = kind_of(specification, name)
                field.show_texts(key, [shown(kind, value) for value in found], MISSING)
            else:
                self._show_code(field, set(found))

    def _build(self, specification: Specification | None, names: tuple[str, ...]) -> None:
        self._shown = specification, names
        while item := self._grid.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        self.fields = {}
        for row, name in enumerate(names):
            kind = kind_of(specification, name)
            field = Choice() if kind == CODE else TextField()
            label = QLabel(DETAIL_TITLES.get(leaf(name), leaf(name).capitalize()))
            label.setObjectName("muted")
            label.setBuddy(field)
            field.setMinimumWidth(60)  # Ellers bestemmer den lengste koden hvor bredt panelet må være.
            field.setToolTip(leaf(name).capitalize() + (", som 31.12.2026" if kind == DATE else " i cm" if kind == NUMBER else ""))
            if kind == CODE:
                field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                for code, text in specification.codes[leaf(name)].items():
                    field.addItem(with_code(text, code), code)
                # Listen som åpnes, skal ha plass til hele navnet og koden.
                field.view().setMinimumWidth(field.view().sizeHintForColumn(0) + 24)
                field.activated.connect(lambda _index, name=name, field=field: self.chosen.emit(name, field.currentData()))
            else:
                field.written.connect(partial(self.chosen.emit, name))
                field.left.connect(self.left)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(field, row, 1)
            self.fields[name] = field

    def _show_code(self, field: Choice, found: set[str]) -> None:
        value = found.pop() if len(found) == 1 else None
        field.setCurrentIndex(field.findData(value) if value else -1)
        # En eldre fil kan ha koder som ikke er i listen lenger.
        unknown = f"{value} (ikke i kodelisten)" if value else MISSING
        field.setPlaceholderText("Flere verdier" if value is None else unknown)
        title = field.toolTip().partition(":")[0]
        field.setToolTip(f"{title}: {field.currentText()}" if field.currentText() else title)

    def commit(self) -> None:
        """Send det brukeren holder på å skrive."""
        for field in list(self.fields.values()):
            if isinstance(field, TextField):
                field.commit()
