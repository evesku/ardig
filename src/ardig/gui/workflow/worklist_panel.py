"""Hvor brukeren er i arbeidslisten, og hvordan en ny lages."""

from __future__ import annotations

from qgis.PyQt.QtCore import QSize, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget

from ...worklist import Worklist

HINT = "Søk etter det du vil gå gjennom, og trykk på «Lag arbeidsliste» under treffene."


class WorklistPanel(QWidget):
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
        self._hint = QLabel(HINT)
        self._hint.setObjectName("muted")
        self._hint.setWordWrap(True)
        self.suggestion = QPushButton()
        self.suggestion.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.suggestion.clicked.connect(lambda: self.suggested.emit())
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        for widget in (self._list, self._hint, self.suggestion):
            self._layout.addWidget(widget)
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

    def fill(self, worklist: Worklist) -> None:
        count, here, approved = len(worklist), worklist.position, len(worklist.approved)
        self._title.setText(worklist.name)
        self._bar.setRange(0, max(count, 1))
        self._bar.setValue(here or 0)
        text = f"{here} av {count}" if here else f"{count} i listen"
        self.status.setText(f"{text}, {approved} godkjent" if approved else text)
        self._show(True)

    def clear(self, suggestion: str = "") -> None:
        """Vis hvordan en liste lages. ``suggestion`` er navnet på den som kan lages med ett trykk."""
        self._title.clear()
        self.status.clear()
        self._bar.reset()
        self.suggestion.setText(suggestion)
        self._show(False)

    def _show(self, filled: bool) -> None:
        self._list.setVisible(filled)
        self._hint.setVisible(not filled)
        self.suggestion.setVisible(not filled and bool(self.suggestion.text()))
