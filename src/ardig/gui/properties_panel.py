"""Nedtrekkslister for egenskapene til flatene som er valgt.

Listene viser bare verdier som er lovlige sammen med dem over. Når en verdi
endres, beholdes de andre hvis de fortsatt er lovlige. Ingenting endres i
dokumentet før alle verdiene er på plass.

Er flere flater valgt, gjelder et valg alle. En egenskap lenger ned beholdes på
hver flate der den fortsatt er lovlig, så flatene kan ha ulike verdier.
"""

from __future__ import annotations

from collections.abc import Mapping

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QComboBox, QGridLayout, QLabel, QWidget

from ..rules import AllowedCombinations

TITLES = {"ARTYPE": "Arealtype", "ARTRESLAG": "Treslag", "ARSKOGBON": "Bonitet", "ARGRUNNF": "Grunnforhold"}


class Choice(QComboBox):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre egenskaper.
        event.ignore()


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

    def edit(self, rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], values: list[list[str]]) -> None:
        """Vis verdiene til hver av flatene. Halvferdige valg fra før forkastes."""
        if rule is not self._rule:
            self._build(rule)
        self._rule, self._codes, self._old = rule, codes, values
        self._values = list(values)
        self._refresh()

    def _build(self, rule: AllowedCombinations) -> None:
        while item := self._grid.takeAt(0):
            item.widget().deleteLater()
        self.choices = {}
        for row, name in enumerate(rule.properties):
            label = QLabel(TITLES.get(name, name.capitalize()))
            label.setObjectName("muted")
            choice = Choice()
            choice.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            choice.activated.connect(lambda _index, row=row: self._activated(row))
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice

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
                choice.setPlaceholderText(f"{self._name(name, value)} (ikke lovlig)" if value else missing)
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
        return self._codes.get(name, {}).get(value, value)
