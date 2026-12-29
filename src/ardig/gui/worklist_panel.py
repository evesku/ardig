"""Hvor langt brukeren er kommet i arbeidslisten."""

from __future__ import annotations

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QVBoxLayout, QWidget

from ..worklist import Worklist


class WorklistPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._title = QLabel()
        self._title.setObjectName("heading")
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(2)
        self._buttons.addWidget(self._title, 1)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._bar.setFixedHeight(6)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(self._buttons)
        layout.addWidget(self._bar)
        self._footer = QHBoxLayout()
        self._footer.addWidget(self.status, 1)
        layout.addLayout(self._footer)
        layout.addStretch()

    def add_button(self, action, below: bool = False) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        (self._footer if below else self._buttons).addWidget(button)

    def fill(self, worklist: Worklist) -> None:
        done, count = len(worklist.approved), len(worklist)
        self._title.setText(worklist.name)
        self._bar.setRange(0, max(count, 1))
        self._bar.setValue(done)
        self.status.setText(f"Alle {count} er godkjent" if done == count else f"{done} av {count} er godkjent")

    def clear(self) -> None:
        """Vis panelet slik det er før en fil er åpnet."""
        self._title.clear()
        self.status.clear()
        self._bar.reset()
