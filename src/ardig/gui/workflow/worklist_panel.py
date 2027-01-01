"""Hvor brukeren er i arbeidslisten, og hvordan en ny lages."""

from __future__ import annotations

from qgis.PyQt.QtCore import QAbstractListModel, QModelIndex, QSize, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListView,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...query import Finder
from ...worklist import Worklist
from .search_panel import describe

HINT = "Lag en spørring på det du vil gå gjennom, og trykk på «Lag arbeidsliste» under treffene."


class ListModel(QAbstractListModel):
    """Objektene i arbeidslisten, med hake ved de godkjente. Teksten lages først når linjen vises."""

    def __init__(self):
        super().__init__()
        self._worklist: Worklist | None = None
        self._finder: Finder | None = None
        self._order: list[int] = []

    def fill(self, finder: Finder | None, worklist: Worklist | None) -> None:
        order = list(worklist.order) if worklist else []
        self._finder = finder
        if worklist is self._worklist and order == self._order:
            # Uten ny liste blir rullingen stående der den er.
            if order:
                self.dataChanged.emit(self.index(0), self.index(len(order) - 1))
            return
        self.beginResetModel()
        self._worklist, self._order = worklist, order
        self.endResetModel()

    def serial(self, row: int) -> int:
        return self._order[row]

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._order)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole or not index.isValid() or index.row() >= len(self._order):
            return None
        serial = self._order[index.row()]
        mark = "✓" if serial in self._worklist.approved else "\u2003"
        return f"{mark}  {describe(self._finder, self._worklist[serial])}"


class WorklistPanel(QWidget):
    chosen = pyqtSignal(int)
    """Brukeren vil gå til objektet med dette serienummeret."""
    suggested = pyqtSignal()
    """Brukeren vil ha listen spesifikasjonen foreslår."""

    def __init__(self):
        super().__init__()
        self._title = QLabel()
        self._title.setObjectName("heading")
        self._title.setWordWrap(True)
        self._title.setTextFormat(Qt.TextFormat.PlainText)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)
        self._footer = QHBoxLayout()
        self._footer.setSpacing(2)
        self._list = QWidget()
        inside = QVBoxLayout(self._list)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(6)
        inside.addWidget(self._title)
        inside.addWidget(self._bar)
        inside.addWidget(self.status)
        inside.addLayout(self._footer)
        self._model = ListModel()
        self.objects = QListView()
        self.objects.setObjectName("hits")
        self.objects.setAccessibleName("Objektene i arbeidslisten")
        self.objects.setModel(self._model)
        self.objects.setUniformItemSizes(True)
        self.objects.setMinimumHeight(70)
        self.objects.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Mellomrom og Z skal gjelde kartet også etter et klikk i listen.
        self.objects.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.objects.clicked.connect(lambda index: self.chosen.emit(self._model.serial(index.row())))
        inside.addWidget(self.objects, 1)
        self._hint = QLabel(HINT)
        self._hint.setObjectName("muted")
        self._hint.setWordWrap(True)
        self.suggestion = QPushButton()
        self.suggestion.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.suggestion.clicked.connect(lambda: self.suggested.emit())
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._layout.addWidget(self._list, 1)
        self._layout.addWidget(self._hint)
        self._layout.addWidget(self.suggestion)
        self._layout.addStretch()
        self.clear()

    def add_button(self, action, named: bool = False) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        styles = Qt.ToolButtonStyle
        button.setToolButtonStyle(styles.ToolButtonTextBesideIcon if named else styles.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if named:
            self._footer.addStretch()
        self._footer.addWidget(button)

    def fill(self, finder: Finder, worklist: Worklist) -> None:
        count, here, approved = len(worklist), worklist.position, len(worklist.approved)
        # Først listen: framdriftslinjen tegner vinduet med en gang, og listen kan da ikke ha objekter som er borte.
        self._model.fill(finder, worklist)
        self._title.setText(worklist.name)
        self._bar.setRange(0, max(count, 1))
        self._bar.setValue(here or 0)
        text = f"{here} av {count}" if here else f"{count} i listen"
        self.status.setText(f"{text}, {approved} godkjent" if approved else text)
        self.objects.selectionModel().clear()
        if here:
            index = self._model.index(here - 1)
            self.objects.setCurrentIndex(index)
            self.objects.scrollTo(index)
        self._show(True)

    def clear(self, suggestion: str = "") -> None:
        """Vis hvordan en liste lages. ``suggestion`` er navnet på den som kan lages med ett trykk."""
        self._model.fill(None, None)
        self._title.clear()
        self.status.clear()
        self._bar.reset()
        self.suggestion.setText(suggestion)
        self._show(False)

    def _show(self, filled: bool) -> None:
        self._list.setVisible(filled)
        self._hint.setVisible(not filled)
        self.suggestion.setVisible(not filled and bool(self.suggestion.text()))
