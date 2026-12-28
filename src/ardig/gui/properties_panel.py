"""Nedtrekkslister for egenskapene til den valgte flaten.

Listene viser bare verdier som er lovlige sammen med dem over. Når en verdi
endres, beholdes de andre hvis de fortsatt er lovlige. Ingenting endres i
dokumentet før alle verdiene er på plass.
"""

from __future__ import annotations

from collections.abc import Mapping

from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QComboBox, QGridLayout, QLabel, QWidget

from ..rules import AllowedCombinations

TITLES = {"ARTYPE": "Arealtype", "ARTRESLAG": "Treslag", "ARSKOGBON": "Bonitet", "ARGRUNNF": "Grunnforhold"}


class _Choice(QComboBox):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre egenskaper.
        event.ignore()


class PropertyEditor(QWidget):
    chosen = pyqtSignal(dict)
    """Nye verdier for egenskapene som er endret, når alle er valgt."""

    def __init__(self):
        super().__init__()
        self._rule: AllowedCombinations | None = None
        self._codes: Mapping[str, Mapping[str, str]] = {}
        self._old: list[str] = []
        self._values: list[str | None] = []
        self.choices: dict[str, _Choice] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)

    def edit(self, rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], values: list[str]) -> None:
        """Vis verdiene til et objekt. Halvferdige valg for det forrige forkastes."""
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
            choice = _Choice()
            choice.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            choice.activated.connect(lambda _index, row=row: self._activated(row))
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice

    def _refresh(self) -> None:
        for row, (name, choice) in enumerate(self.choices.items()):
            value, before = self._values[row], self._values[:row]
            choice.clear()
            options = [] if None in before else self._rule.options(before)
            choice.setEnabled(len(options) > 1 or (bool(options) and value not in options))
            for option in options:
                choice.addItem(self._name(name, option), option)
            if value in options:
                choice.setCurrentIndex(options.index(value))
            else:
                # Tom, eller en verdi som finnes i filen uten å være lovlig her.
                choice.setPlaceholderText(f"{self._name(name, value)} (ikke lovlig)" if value else "Velg …")
                choice.setCurrentIndex(-1)

    def _activated(self, row: int) -> None:
        choice = list(self.choices.values())[row]
        self._values = self._rule.complete([*self._values[:row], choice.currentData()], self._old)
        self._refresh()
        if None in self._values:
            return
        new = {n: v for n, v, old in zip(self.choices, self._values, self._old) if v != old}
        if new:
            self.chosen.emit(new)

    def _name(self, name: str, value: str) -> str:
        return self._codes.get(name, {}).get(value, value)
