"""Fotodato, opphav og andre verdier som settes på det brukeren endrer."""

from __future__ import annotations

from datetime import date

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QDate, QLocale, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...rules import Specification, coded
from ..common import Choice

KEEP = "Behold"
OFF = "Verdiene på det du endrer blir stående."
ON = "Settes på det du endrer."
UNKNOWN = "Spesifikasjonen for filen har ingen regler for dette."
INITIALS = "ardig/initialer"
SUGGESTED = 5
"""Flest forslag til fotodato i hver av de to delene av listen, så bare de mest aktuelle står der."""
TITLES = {"OPPHAV": "Opphav", "KLASSIFISERINGSMETODE": "Metode"}


class _DateEdit(QDateEdit):
    def wheelEvent(self, event) -> None:
        # Hjulet skal rulle panelet, ikke endre datoen.
        event.ignore()


class _Initials(QLineEdit):
    """Høyst tre bokstaver, som blir store og huskes til neste gang."""

    def __init__(self):
        super().__init__(QgsSettings().value(INITIALS, "") or "")
        self.setMaxLength(3)
        self.setFixedWidth(64)
        self.setToolTip("Settes foran alt du skriver i «Streng», og huskes til neste gang")
        self.textEdited.connect(self._edited)

    def _edited(self, text: str) -> None:
        place = self.cursorPosition()
        self.setText("".join(letter for letter in text if letter.isalpha()).upper()[:3])
        self.setCursorPosition(place)
        QgsSettings().setValue(INITIALS, self.text())


class RegistrationPanel(QWidget):
    changed = pyqtSignal()
    dates_wanted = pyqtSignal(bool)
    """Om forslagene til fotodato vises nå."""
    suggested = pyqtSignal(object)
    """Datoen brukeren valgte blant forslagene."""

    def __init__(self):
        super().__init__()
        self.use = QCheckBox("Bruk fotodato")
        self.unsure = QCheckBox("Merk usikre strekk med 3 (beta)")
        self.unsure.setToolTip(
            "Synbarhet 3 på nye strekk på minst 10 m der kanten er utydelig i flybildet. Ellers 0"
        )
        self.edit = _DateEdit(QDate.currentDate())
        self.edit.setLocale(QLocale(QLocale.Language.NorwegianBokmal, QLocale.Country.Norway))
        self.edit.setDisplayFormat("dd.MM.yyyy")
        self.edit.setCalendarPopup(True)
        self.edit.setMinimumDate(QDate(1935, 1, 1))
        self.edit.setToolTip("Datafangstdato og verifiseringsdato")
        self.suggestions = Choice()
        self.suggestions.setToolTip("Fotodatoene til flybildene i Norge i bilder som dekker midten av kartet")
        self.suggestions.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.suggestions.setMinimumContentsLength(12)
        self.suggestions.setSizeAdjustPolicy(Choice.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.suggestions.activated.connect(self._pick)
        self._supported = False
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
        layout.addWidget(self.suggestions)
        layout.addLayout(self._grid)
        layout.addWidget(self.unsure)
        layout.addWidget(self._hint)
        self.initials = _Initials()
        self.initials.textChanged.connect(lambda: self.changed.emit())
        self._initials_row = QWidget()
        initials = QHBoxLayout(self._initials_row)
        initials.setContentsMargins(0, 0, 0, 0)
        initials.addWidget(QLabel("Initialer foran «Streng»"), 1)
        initials.addWidget(self.initials)
        layout.addWidget(self._initials_row)
        self.use.toggled.connect(self._update)
        self.edit.dateChanged.connect(self._update)
        self.unsure.toggled.connect(self._update)
        self.suggest([], "")
        self.reset(None)

    @property
    def date(self) -> date | None:
        if not self.use.isChecked():
            return None
        chosen = self.edit.date()
        return date(chosen.year(), chosen.month(), chosen.day())

    @property
    def mark_unsure(self) -> bool:
        return self.unsure.isChecked()

    def use_date(self, chosen: date) -> bool:
        """Slå på denne fotodatoen. False når spesifikasjonen ikke har regler for det."""
        if self.use.isEnabled():
            self.edit.setDate(QDate(chosen.year, chosen.month, chosen.day))
            self.use.setChecked(True)
        return self.use.isEnabled()

    def suggest(self, projects: list, status: str) -> None:
        """Vis disse flybildene som forslag, de i bakgrunnskartet først. ``status`` står der når ingen velges."""
        box = self.suggestions
        box.clear()
        groups = (
            ("I bakgrunnskartet", [p for p in projects if p.in_mosaic]),
            ("Andre flybilder", [p for p in projects if not p.in_mosaic]),
        )
        for title, found in groups:
            if not found:
                continue
            box.addItem(title, None)
            box.model().item(box.count() - 1).setEnabled(False)
            for project in found[:SUGGESTED]:
                # Uten kjent dag står 1. januar.
                year = (project.date.month, project.date.day) == (1, 1)
                note = " (trolig bare årstall)" if year else ""
                box.addItem(f"{project.date:%d.%m.%Y}{note}  {project.name}", project.date)
        box.setPlaceholderText(status or "Velg dato fra et flybilde …")
        box.setEnabled(bool(projects))
        box.setCurrentIndex(-1)

    def _pick(self, row: int) -> None:
        chosen = self.suggestions.itemData(row)
        self.suggestions.setCurrentIndex(-1)  # Datoen står i feltet over.
        if chosen:
            self.suggested.emit(chosen)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.dates_wanted.emit(self._dates)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.dates_wanted.emit(False)

    @property
    def values(self) -> dict[str, str]:
        """Verdiene som er valgt, for egenskapene som ikke skal beholdes."""
        return {name: value for name, choice in self.choices.items() if (value := choice.currentData())}

    @property
    def summary(self) -> str:
        """Hva som settes på det som endres, på én linje. Tomt når alt er av."""
        parts = [f"fotodato {self.date:%d.%m.%Y}"] if self.date else []
        parts += [choice.currentText() for choice in self.choices.values() if choice.currentData()]
        parts += ["3 på usikre strekk"] if self.mark_unsure else []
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
                choice.addItem(coded(code, text), code)
            choice.currentIndexChanged.connect(self._update)
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice
        dates = bool(specification and specification.photo_dates)
        self._supported = dates or bool(self.choices)
        self._initials_row.setVisible(bool(specification and specification.free_text))
        self.use.setEnabled(dates)
        self.use.setChecked(False)
        marks = bool(specification and "KVALITET.SYNBARHET" in specification.redrawn)
        self.unsure.setChecked(False)
        self.unsure.setVisible(marks)
        self._dates = dates
        self.suggestions.setVisible(dates)
        if self.isVisible():
            self.dates_wanted.emit(dates)
        self._update()

    def _update(self) -> None:
        self.edit.setMaximumDate(QDate.currentDate())
        self.edit.setEnabled(self.use.isChecked())
        on = self.use.isChecked() or bool(self.values) or self.mark_unsure
        self._hint.setText(ON if on else OFF if self._supported else UNKNOWN)
        self.changed.emit()
