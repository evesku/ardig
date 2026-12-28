"""Fotodato, opphav og andre verdier som settes på det brukeren endrer."""

from __future__ import annotations

from datetime import date

from qgis.PyQt.QtCore import QDate, QLocale, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QCheckBox, QDateEdit, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..rules import Specification
from .properties_panel import Choice

KEEP = "Behold"
OFF = "Verdiene på det du endrer blir stående."
ON = "Settes på det du endrer."
UNKNOWN = "Spesifikasjonen for filen har ingen regler for dette."
TITLES = {"OPPHAV": "Opphav", "KLASSIFISERINGSMETODE": "Metode"}


class _DateEdit(QDateEdit):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre datoen.
        event.ignore()


class RegistrationPanel(QWidget):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.use = QCheckBox("Bruk fotodato")
        self.edit = _DateEdit(QDate.currentDate())
        self.edit.setLocale(QLocale(QLocale.Language.NorwegianBokmal, QLocale.Country.Norway))
        self.edit.setDisplayFormat("dd.MM.yyyy")
        self.edit.setCalendarPopup(True)
        self.edit.setMinimumDate(QDate(1935, 1, 1))
        self.edit.setToolTip("Datafangstdato og verifiseringsdato")
        self.choices: dict[str, Choice] = {}
        self._grid = QGridLayout()
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._hint = QLabel(OFF)
        self._hint.setObjectName("hint")
        self._hint.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.use, 1)
        row.addWidget(self.edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addLayout(self._grid)
        layout.addWidget(self._hint)
        self.use.toggled.connect(self._update)
        self.edit.dateChanged.connect(self._update)
        self.reset(None)

    @property
    def date(self) -> date | None:
        if not self.use.isChecked():
            return None
        chosen = self.edit.date()
        return date(chosen.year(), chosen.month(), chosen.day())

    def use_date(self, chosen: date) -> bool:
        """Slå på denne fotodatoen. False når spesifikasjonen ikke har regler for det."""
        if self.use.isEnabled():
            self.edit.setDate(QDate(chosen.year, chosen.month, chosen.day))
            self.use.setChecked(True)
        return self.use.isEnabled()

    @property
    def values(self) -> dict[str, str]:
        """Verdiene som er valgt, for egenskapene som ikke skal beholdes."""
        return {name: value for name, choice in self.choices.items() if (value := choice.currentData())}

    @property
    def summary(self) -> str:
        """Hva som settes på det som endres, på én linje. Tomt når alt er av."""
        parts = [f"fotodato {self.date:%d.%m.%Y}"] if self.date else []
        parts += [choice.currentText() for choice in self.choices.values() if choice.currentData()]
        return ", ".join(parts)

    def reset(self, specification: Specification | None) -> None:
        """Slå av alt. En ny fil kan være tegnet etter et annet bilde."""
        while item := self._grid.takeAt(0):
            item.widget().deleteLater()
        self.choices = {}
        for row, name in enumerate(specification.registration if specification else ()):
            label = QLabel(TITLES.get(name, name.capitalize()))
            label.setObjectName("muted")
            choice = Choice()
            choice.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            choice.setToolTip(name.capitalize())
            choice.addItem(KEEP, None)
            for code, text in specification.codes[name].items():
                choice.addItem(text, code)
            choice.currentIndexChanged.connect(self._update)
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice
        dates = bool(specification and specification.photo_dates)
        self._supported = dates or bool(self.choices)
        self.use.setEnabled(dates)
        self.use.setChecked(False)
        self._update()

    def _update(self) -> None:
        self.edit.setMaximumDate(QDate.currentDate())
        self.edit.setEnabled(self.use.isChecked())
        on = self.use.isChecked() or bool(self.values)
        self._hint.setText(ON if on else OFF if self._supported else UNKNOWN)
        self.changed.emit()
