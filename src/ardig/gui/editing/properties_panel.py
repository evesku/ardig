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

from qgis.PyQt.QtCore import QEvent, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ...details import CODE, DATE, LONGEST, NUMBER, TEXT, kind_of, leaf, shown
from ...rules import AllowedCombinations, Specification, coded
from ..common import Choice, frame_missing

TITLES = {"ARTYPE": "Arealtype", "ARTRESLAG": "Treslag", "ARSKOGBON": "Bonitet", "ARGRUNNF": "Grunnforhold"}
DETAIL_TITLES = {
    "KLASSIFISERINGSMETODE": "Metode",
    "ARAVGRTYPE": "Avgrensning",
    "DATAFANGSTDATO": "Datafangst",
    "VERIFISERINGSDATO": "Verifisert",
    "DATAFANGSTMETODE": "Målemetode",
}
DETAIL_HEIGHT, HEADING_HEIGHT = 31, 18
LABEL_WIDTH = 84
"""Så listene for klassen og feltene under står rett under hverandre."""
MISSING, SOME_MISSING, OPTIONAL = "Mangler", "Mangler på noen", "Valgfri"


class TextField(QLineEdit):
    """Friteksten på flatene som er valgt. Den er skrevet når feltet forlates, og Esc angrer den."""

    written = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren er ferdig i feltet, og tastene skal virke i kartet igjen."""

    def __init__(self, required: bool = False):
        super().__init__()
        self._required = required
        self.setObjectName("compact")
        self._shown: tuple[object, list[str]] = (None, [])
        self.returnPressed.connect(self._finish)

    def show_texts(self, key: object, texts: list[str], hint: str) -> None:
        """Vis teksten til hver av flatene. Det brukeren holder på å skrive på de samme flatene, blir stående."""
        found = set(texts)
        several = SOME_MISSING if self._required and "" in found else "Flere verdier"
        self.setPlaceholderText(several if len(found) > 1 else hint)
        if self.isModified() and self._shown == (key, texts):
            return
        self._shown = key, texts
        self.setText(found.pop() if len(found) == 1 else "")
        self.setCursorPosition(0)

    @property
    def missing(self) -> bool:
        """Om en påkrevd verdi mangler på minst ett av objektene, og brukeren ikke har skrevet noe her."""
        return self._required and "" in self._shown[1] and not self.text()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.missing:
            frame_missing(self)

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
        self._old: list[list[str | None]] = []
        self._values: list[list[str | None]] = []
        self.choices: dict[str, Choice] = {}
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._grid.setColumnMinimumWidth(0, LABEL_WIDTH)

    def edit(
        self, rule: AllowedCombinations, codes: Mapping[str, Mapping[str, str]], values: list[list[str | None]]
    ) -> None:
        """Vis verdiene til hver av flatene, None når en mangler. Halvferdige valg fra før forkastes."""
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
            label.setToolTip(name)
            choice = Choice()
            choice.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            choice.setMinimumWidth(60)
            choice.activated.connect(lambda _index, row=row: self._activated(row))
            label.setBuddy(choice)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(choice, row, 1)
            self.choices[name] = choice

    def _refresh(self) -> None:
        for row, (name, choice) in enumerate(self.choices.items()):
            found = {values[row] for values in self._values}
            choice.missing = None in found
            value = found.pop() if len(found) == 1 else None
            choice.clear()
            options = self._options(row)
            choice.setEnabled(len(options) > 1 or (bool(options) and value not in options))
            for option in options:
                choice.addItem(self._name(name, option), option)
            if value in options:
                choice.setCurrentIndex(options.index(value))
            else:
                # Tom, eller en verdi som finnes i filen uten å være lovlig her. Mangler en
                # verdi over, er det ikke avgjort om den er lovlig.
                empty = (SOME_MISSING if len(found) > 0 else MISSING) if choice.missing else "Flere verdier"
                known = self._name(name, value) if value else ""
                choice.setPlaceholderText((f"{known}, ikke lovlig" if options else known) if value else empty)
                choice.setCurrentIndex(-1)
            choice.update()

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
        return coded(value, self._codes.get(name, {}).get(value))


class DetailEditor(QWidget):
    """Resten av egenskapene til flatene eller grensen som er valgt. Hver av dem endres for seg."""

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
                field.show_texts(key, [shown(kind, value) for value in found], OPTIONAL if kind == TEXT else MISSING)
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
            field = Choice() if kind == CODE else TextField(required=kind != TEXT)
            label = QLabel(DETAIL_TITLES.get(leaf(name), leaf(name).capitalize()))
            label.setObjectName("muted")
            label.setBuddy(field)
            field.setMinimumWidth(60)  # Ellers bestemmer den lengste koden hvor bredt panelet må være.
            field.setToolTip(leaf(name).capitalize() + (", som 31.12.2026" if kind == DATE else " i cm" if kind == NUMBER else ""))
            if kind == CODE:
                field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                for code, text in specification.codes[leaf(name)].items():
                    field.addItem(coded(code, text), code)
                # Listen som åpnes, skal ha plass til hele navnet og koden.
                field.view().setMinimumWidth(field.view().sizeHintForColumn(0) + 24)
                field.activated.connect(lambda _index, name=name, field=field: self.chosen.emit(name, field.currentData()))
            else:
                field.written.connect(partial(self.chosen.emit, name))
                field.left.connect(self.left)
            if kind == TEXT:
                field.setMaxLength(LONGEST)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(field, row, 1)
            self.fields[name] = field

    @property
    def room(self) -> int:
        """Høyden feltene trenger."""
        return DETAIL_HEIGHT * len(self.fields)

    def _show_code(self, field: Choice, found: set[str]) -> None:
        field.missing = "" in found
        several = SOME_MISSING if field.missing else "Flere verdier"
        value = found.pop() if len(found) == 1 else None
        field.setCurrentIndex(field.findData(value) if value else -1)
        # En eldre fil kan ha koder som ikke er i listen lenger.
        unknown = f"{value} (ikke i kodelisten)" if value else MISSING
        field.setPlaceholderText(several if value is None else unknown)
        field.update()
        title = field.toolTip().partition(":")[0]
        field.setToolTip(f"{title}: {field.currentText()}" if field.currentText() else title)

    def commit(self) -> None:
        """Send det brukeren holder på å skrive."""
        for field in list(self.fields.values()):
            if isinstance(field, TextField):
                field.commit()


class OptionalEditor(QWidget):
    """Det brukeren kan fylle ut uten at det er påkrevd: friteksten på en flate, og informasjon."""

    def __init__(self):
        super().__init__()
        self._heading = QLabel("Valgfritt")
        self._heading.setObjectName("optional")
        self._heading.setIndent(0)
        self._heading.setFixedHeight(HEADING_HEIGHT)
        self._text_label = QLabel()
        self._text_label.setObjectName("muted")
        self.text = TextField()
        self._text_label.setBuddy(self.text)
        self.details = DetailEditor()
        row = QGridLayout()
        row.setColumnStretch(1, 1)
        row.setColumnMinimumWidth(0, LABEL_WIDTH)
        row.addWidget(self._text_label, 0, 0)
        row.addWidget(self.text, 0, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._heading)
        layout.addLayout(row)
        layout.addWidget(self.details)
        self.show_text("")

    def show_text(self, title: str) -> None:
        """Vis feltet for fritekst med denne ledeteksten, eller skjul det når den er tom."""
        self._text_label.setText(title)
        for widget in (self._text_label, self.text):
            widget.setVisible(bool(title))

    @property
    def used(self) -> bool:
        return not self.text.isHidden() or bool(self.details.fields)

    @property
    def room(self) -> int:
        """Høyden delen trenger, med luften over."""
        if not self.used:
            return 0
        return HEADING_HEIGHT + 8 + self.details.room + (0 if self.text.isHidden() else DETAIL_HEIGHT)

    def commit(self) -> None:
        self.text.commit()
        self.details.commit()


class NewProperty(QWidget):
    """Navnet og verdien til en egenskap som ikke finnes ennå. Enter legger den til."""

    added = pyqtSignal(str, str)
    left = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.name, self.value = QLineEdit(), QLineEdit()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for field, hint, tip in (
            (self.name, "Ny egenskap", "Navnet, som LTEMA. Skriv KVALITET.SYNBARHET for en underegenskap"),
            (self.value, "Verdi", "Verdien. Enter legger til egenskapen"),
        ):
            field.setObjectName("compact")
            field.setPlaceholderText(hint)
            field.setAccessibleName(f"{hint} på ny egenskap" if field is self.value else hint)
            field.setToolTip(tip)
            field.setMinimumWidth(60)
            field.installEventFilter(self)
            field.returnPressed.connect(self._enter)
            layout.addWidget(field, 1)

    def clear(self) -> None:
        self.name.clear()
        self.value.clear()

    def commit(self) -> None:
        """Legg til egenskapen når både navnet og verdien er skrevet."""
        if self.name.text().strip() and self.value.text().strip():
            self.added.emit(self.name.text(), self.value.text())

    def _enter(self) -> None:
        if self.name.hasFocus() and self.name.text().strip() and not self.value.text().strip():
            self.value.setFocus()
        elif self.name.text().strip() or self.value.text().strip():
            self.added.emit(self.name.text(), self.value.text())
        else:
            self.left.emit()

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.clear()
            self.left.emit()
            return True
        return False


class OtherProperties(QWidget):
    """Resten av egenskapene i filen, som sjelden trenger å endres. Alt kan endres, og ingenting er skjult."""

    chosen = pyqtSignal(str, str)
    """Nøkkelen til egenskapen, og den nye verdien. Tom tekst fjerner den."""
    left = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._heading = QLabel()
        self._heading.setObjectName("optional")
        self._heading.setIndent(0)
        self._heading.setFixedHeight(HEADING_HEIGHT)
        self._shown: tuple[object, tuple[str, ...]] = (None, ())
        self._key: object = ()
        self.fields: dict[str, Choice | TextField] = {}
        self.new = NewProperty()
        self.new.left.connect(self.left)
        self._grid = QGridLayout()
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(1, 1)
        self._grid.setColumnMinimumWidth(0, LABEL_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._heading)
        layout.addLayout(self._grid)
        layout.addWidget(self.new)

    def edit(self, title: str, codes: Mapping[str, Mapping[str, str]], key: object, found: list[dict[str, str]]) -> None:
        """Vis egenskapene til hvert av objektene. ``key`` sier hvilke objekter det er."""
        self._heading.setText(title)
        if key != self._key:
            self._key = key
            self.new.clear()
        names = tuple(dict.fromkeys(name for each in found for name in each))
        if (codes, names) != self._shown:
            self._build(codes, names)
        for name, field in self.fields.items():
            texts = [each.get(name, "") for each in found]
            some = SOME_MISSING if any(name not in each for each in found) else "Flere verdier"
            if isinstance(field, TextField):
                field.show_texts(key, texts, "Uten verdi")
                if len(set(texts)) > 1:
                    field.setPlaceholderText(some)
                field.setToolTip("\n".join(filter(None, (name, field.text()))))
            else:
                value = texts[0] if len(set(texts)) == 1 else None
                field.setCurrentIndex(-1 if value is None else field.findData(value))
                field.setPlaceholderText(some if value is None else f"{value} (ikke i kodelisten)" if value else "Uten verdi")

    def _build(self, codes: Mapping[str, Mapping[str, str]], names: tuple[str, ...]) -> None:
        self._shown = codes, names
        while item := self._grid.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        self.fields = {}
        for row, name in enumerate(names):
            plain = leaf(name.partition("#")[0])
            label = QLabel(leaf(name).replace("#", " ").capitalize())
            label.setObjectName("muted")
            label.setToolTip(name)
            if plain in codes:
                field = Choice()
                field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                for code, text in codes[plain].items():
                    field.addItem(coded(code, text), code)
                field.view().setMinimumWidth(field.view().sizeHintForColumn(0) + 24)
                field.activated.connect(lambda _index, name=name, field=field: self.chosen.emit(name, field.currentData()))
            else:
                field = TextField()
                field.written.connect(partial(self._written, name, field))
                field.left.connect(self.left)
            field.setMinimumWidth(60)
            label.setBuddy(field)
            self._grid.addWidget(label, row, 0)
            self._grid.addWidget(field, row, 1)
            self.fields[name] = field

    def _written(self, name: str, field: TextField, text: str) -> None:
        # Et felt med ulike verdier er tomt, så det betyr ikke at de skal fjernes.
        if text.strip() or field.old:
            self.chosen.emit(name, text)

    @property
    def used(self) -> bool:
        """Også uten andre egenskaper, for det kan legges til nye."""
        return bool(self._key)

    @property
    def room(self) -> int:
        """Høyden delen trenger, med luften over."""
        return HEADING_HEIGHT + 8 + DETAIL_HEIGHT * (len(self.fields) + 1) if self.used else 0

    def commit(self) -> None:
        for field in list(self.fields.values()):
            if isinstance(field, TextField):
                field.commit()
        self.new.commit()
