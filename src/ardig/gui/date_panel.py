"""Fotodatoen som settes på det brukeren endrer."""

from __future__ import annotations

from datetime import date

from qgis.PyQt.QtCore import QDate, QLocale, pyqtSignal
from qgis.PyQt.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QLabel, QVBoxLayout, QWidget

OFF = "Datoene på det du endrer blir stående."
ON = "Settes som datafangstdato og verifiseringsdato på det du endrer."
UNKNOWN = "Spesifikasjonen for filen har ingen regler for fotodato."


class _DateEdit(QDateEdit):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre datoen.
        event.ignore()


class DatePanel(QWidget):
    changed = pyqtSignal(object)
    """Datoen som skal brukes, eller None."""

    def __init__(self):
        super().__init__()
        self.use = QCheckBox("Bruk fotodato")
        self.edit = _DateEdit(QDate.currentDate())
        self.edit.setLocale(QLocale(QLocale.Language.NorwegianBokmal, QLocale.Country.Norway))
        self.edit.setDisplayFormat("dd.MM.yyyy")
        self.edit.setCalendarPopup(True)
        self.edit.setMinimumDate(QDate(1935, 1, 1))
        self._hint = QLabel(OFF)
        self._hint.setObjectName("hint")
        self._hint.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.use, 1)
        row.addWidget(self.edit)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self._hint)
        self.use.toggled.connect(self._update)
        self.edit.dateChanged.connect(self._update)
        self.reset(False)

    @property
    def date(self) -> date | None:
        if not self.use.isChecked():
            return None
        chosen = self.edit.date()
        return date(chosen.year(), chosen.month(), chosen.day())

    def reset(self, supported: bool) -> None:
        """Slå av datoen. En ny fil kan være tegnet etter et annet bilde."""
        self._supported = supported
        self.use.setEnabled(supported)
        self.use.setChecked(False)
        self._update()

    def _update(self) -> None:
        self.edit.setMaximumDate(QDate.currentDate())
        self.edit.setEnabled(self.use.isChecked())
        self._hint.setText(ON if self.use.isChecked() else OFF if self._supported else UNKNOWN)
        self.changed.emit(self.date)
