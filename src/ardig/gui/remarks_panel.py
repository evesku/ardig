"""Liste over flatene og stedene som har feil eller merknader, så brukeren kan gå fra den ene til den neste."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from qgis.PyQt.QtCore import QSize, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QToolButton, QVBoxLayout, QWidget

from ..sosi import Document
from ..topology import Problem, is_area_point

HEIGHT = 70
INDEX = Qt.ItemDataRole.UserRole


class RemarksPanel(QWidget):
    chosen = pyqtSignal(int)
    """Gruppenummeret til flaten brukeren vil gå til. -1 er det første stedet uten flate, -2 det andre, og så videre."""

    def __init__(self):
        super().__init__()
        self._title = QLabel()
        self._title.setObjectName("heading")
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(2)
        self._buttons.addWidget(self._title, 1)
        self.list = QListWidget()
        self.list.setMinimumHeight(HEIGHT)
        self.list.setUniformItemSizes(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._choose)
        self.list.itemClicked.connect(self._choose)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(self._buttons)
        layout.addWidget(self.list, 1)
        layout.addStretch()
        self._indexes: list[int] = []
        self._texts: list[str] = []
        self._current: int | None = None
        """Gruppenummeret brukeren sist var på, også når merknaden er rettet."""
        self.clear()

    @property
    def count(self) -> int:
        return len(self._indexes)

    def add_button(self, action) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        self._buttons.addWidget(button)

    def clear(self) -> None:
        self._current = None
        self._fill([], [])

    def fill(
        self, document: Document, *sources: Mapping[int, Iterable[Problem]], places: Sequence[str] = ()
    ) -> None:
        """Vis flatene i ``sources``: feil i geometrien og merknader. Det som må rettes kommer først.

        ``places`` er meldingene for steder uten flate, og står øverst.
        """
        found: dict[int, list[Problem]] = {}
        for source in sources:
            for index, problems in source.items():
                if index >= len(document.groups):
                    continue
                group = document.groups[index]
                if problems and (group.name == "FLATE" or is_area_point(group)):
                    found.setdefault(index, []).extend(problems)
        indexes = sorted(found, key=lambda index: (all(p.advisory for p in found[index]), index))
        texts = [
            f"{document.groups[index].serial}: " + ". ".join(dict.fromkeys(p.message for p in found[index]))
            for index in indexes
        ]
        indexes = [*(-1 - number for number in range(len(places))), *indexes]
        texts = [*places, *texts]
        if (indexes, texts) != (self._indexes, self._texts):
            self._fill(indexes, texts)

    def follow(self, index: int | None) -> None:
        """Marker flaten som er valgt i kartet. Er den ikke i listen, huskes stedet."""
        if index is not None:
            self._current = index
        self._mark(index)

    def step(self, forward: bool = True) -> int | None:
        """Gå til den neste eller forrige. Etter den siste kommer den første."""
        if not self._indexes:
            return None
        row = self._next_row(forward)
        self._current = self._indexes[row]
        self._mark(self._current)
        self.chosen.emit(self._current)
        return row

    def _next_row(self, forward: bool) -> int:
        count = len(self._indexes)
        if self._current is None:
            return 0 if forward else count - 1
        if self._current in self._indexes:
            return (self._indexes.index(self._current) + (1 if forward else -1)) % count
        # Merknaden er rettet, eller flaten har ingen. Fortsett fra stedet i filen.
        later = [row for row, index in enumerate(self._indexes) if index > self._current]
        earlier = [row for row, index in enumerate(self._indexes) if index < self._current]
        return (later or [0])[0] if forward else (earlier or [count - 1])[-1]

    def _fill(self, indexes: list[int], texts: list[str]) -> None:
        self._indexes, self._texts = indexes, texts
        place = self.list.verticalScrollBar().value()
        self.list.blockSignals(True)
        self.list.clear()
        for index, text in zip(indexes, texts):
            item = QListWidgetItem(text)
            item.setData(INDEX, index)
            item.setToolTip(text)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.list.setVisible(bool(indexes))
        what = ("sted", "steder") if any(index < 0 for index in indexes) else ("flate", "flater")
        self._title.setText(f"{len(indexes)} {what[len(indexes) != 1]}" if indexes else "Ingen merknader")
        self.list.verticalScrollBar().setValue(place)
        self._mark(self._current)

    def _mark(self, index: int | None) -> None:
        self.list.blockSignals(True)
        self.list.setCurrentRow(self._indexes.index(index) if index in self._indexes else -1)
        self.list.blockSignals(False)

    def _choose(self, item: QListWidgetItem | None, *_previous) -> None:
        if item is not None:
            self._current = item.data(INDEX)
            self.chosen.emit(self._current)
