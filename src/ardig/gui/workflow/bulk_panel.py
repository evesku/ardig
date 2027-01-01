"""Skjemaet som gir alle treffene i et søk de samme egenskapene."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from ...details import CODE, DATE, LONGEST, TEXT, Filling, editable_properties, kind_of, leaf, plan_details
from ...properties import with_initials
from ...query import Record
from ...rules import coded
from ...session import Session
from ...sosi import SosiError
from ..common import DETAIL_TITLES, INITIALS, Choice

KINDS = {"flater": ("flate", "flater"), "grenser": ("grense", "grenser")}


class BulkPanel(QWidget):
    """Ett felt for hver egenskap treffene kan ha. Tomme felt endres ikke."""

    applied = pyqtSignal(list)
    """Det som skal endres, som ``Filling``."""
    closed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._session: Session | None = None
        self._records: list[Record] = []
        self._plan: list[Filling] = []
        self.fields: dict[str, Choice | QLineEdit] = {}
        self._grid = QGridLayout()
        self._grid.setColumnStretch(1, 1)
        self._grid.setVerticalSpacing(6)
        self.overwrite = QCheckBox("Overskriv verdier som finnes")
        self.overwrite.toggled.connect(lambda _on: self._preview())
        self.preview = QLabel()
        self.preview.setObjectName("muted")
        self.preview.setWordWrap(True)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.apply = QPushButton("Endre")
        self.apply.clicked.connect(self._apply)
        cancel = QPushButton("Avbryt")
        cancel.clicked.connect(self.closed)
        buttons = QHBoxLayout()
        buttons.addWidget(self.apply, 1)
        buttons.addWidget(cancel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        # Knappene øverst, så de synes uten å rulle i et lavt panel.
        layout.addLayout(buttons)
        layout.addWidget(self.overwrite)
        layout.addLayout(self._grid)
        layout.addWidget(self.preview)

    def start(self, session: Session, records: Iterable[Record]) -> None:
        """Nytt skjema, med tomme felt."""
        self._session = session
        while item := self._grid.takeAt(0):
            item.widget().hide()
            item.widget().deleteLater()
        self.fields = {}
        self.overwrite.setChecked(False)
        self.set_records(records)

    def set_records(self, records: Iterable[Record]) -> None:
        """Treffene som skal endres. Det brukeren har fylt ut, blir stående."""
        self._records = [record for record in records if record.group.serial is not None]
        specification = self._session.specification
        # Punkt uten egenskaper å fylle ut gir ingen felt.
        found: dict[str, None] = {}
        for record in self._records:
            found.update(dict.fromkeys(editable_properties(specification, record.group)))
        free = specification.free_text.property if specification.free_text else None
        texts = {free, *(path for paths in specification.optional.values() for path in paths)}
        for path in sorted(found, key=lambda path: path in texts):  # Fritekstene nederst.
            if path not in self.fields:
                self._add(path)
        self._preview()

    def _add(self, path: str) -> None:
        specification = self._session.specification
        free = specification.free_text.property if specification.free_text else None
        kind = TEXT if path == free else kind_of(specification, path)
        if kind == CODE:
            field = Choice()
            field.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            field.addItem("Ikke endre", "")
            for code, text in specification.codes[leaf(path)].items():
                field.addItem(coded(code, text), code)
            field.view().setMinimumWidth(field.view().sizeHintForColumn(0) + 24)
            field.currentIndexChanged.connect(lambda _index: self._preview())
        else:
            field = QLineEdit()
            field.setObjectName("compact")
            field.setPlaceholderText("31.12.2026" if kind == DATE else "")
            if kind == TEXT:
                field.setMaxLength(LONGEST)
            field.textChanged.connect(lambda _text: self._preview())
            field.returnPressed.connect(self._apply)
        field.setMinimumWidth(60)
        label = QLabel(_title(path))
        label.setObjectName("muted")
        label.setBuddy(field)
        row = len(self.fields)
        self._grid.addWidget(label, row, 0)
        self._grid.addWidget(field, row, 1)
        self.fields[path] = field

    def _values(self) -> dict[str, str]:
        specification = self._session.specification
        free = specification.free_text.property if specification.free_text else None
        values = {}
        for path, field in self.fields.items():
            text = (field.currentData() if isinstance(field, Choice) else field.text()).strip()
            if text and path == free:
                text = with_initials(text, QgsSettings().value(INITIALS, "") or "")
            if text:
                values[path] = text
        return values

    def _preview(self) -> None:
        if not self._session:
            return
        self._plan, values = [], self._values()
        serials = [record.group.serial for record in self._records]
        try:
            self._plan = plan_details(
                self._session.document, serials, values, self._session.specification, self.overwrite.isChecked()
            )
        except SosiError as error:
            self.preview.setText(f"{error}.")
        else:
            lines = [self._line(filling) for filling in self._plan]
            self.preview.setText("\n".join(lines) or "Fyll ut det som skal endres. Tomme felt blir ikke rørt.")
        changed = {serial for filling in self._plan for serial in filling.change}
        self.apply.setText(f"Endre {self._counted(changed)}" if changed else "Endre")
        self.apply.setEnabled(bool(changed))

    def _line(self, filling: Filling) -> str:
        specification = self._session.specification
        codes = specification.codes.get(leaf(filling.path), {})
        field = self.fields[filling.path]
        said = coded(filling.value, codes.get(filling.value)) if isinstance(field, Choice) else field.text().strip()
        text = f"{_title(filling.path)} {said}: {self._counted(filling.change)} får verdien"
        if filling.replaced:
            text += f". {filling.replaced} av dem har en annen fra før"
        if filling.kept:
            text += f". {filling.kept} har en annen fra før og beholder den"
        if filling.locked:
            text += f". {filling.locked} hoppes over, fordi filen har kvaliteten på én linje"
        return f"{text}."

    def _counted(self, serials: Iterable[int]) -> str:
        kinds = {record.group.serial: record.kind for record in self._records}
        return counted(Counter(kinds[serial] for serial in serials))

    def _apply(self) -> None:
        self._preview()
        if self.apply.isEnabled():
            self.applied.emit(self._plan)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)


def counted(kinds: Counter) -> str:
    """«3 flater og 1 grense»."""
    parts = []
    for kind in ("flater", "grenser", "punkter"):
        if count := kinds[kind]:
            one, many = KINDS.get(kind, ("punkt", "punkt"))
            parts.append(f"{count} {one if count == 1 else many}")
    return " og ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts) or "0 objekter"


def _title(path: str) -> str:
    return DETAIL_TITLES.get(leaf(path), leaf(path).capitalize())
