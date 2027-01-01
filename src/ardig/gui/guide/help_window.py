"""Det lille vinduet «Hjelp», om det brukeren holder på med."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from qgis.PyQt.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .view import PageView


class HelpWindow(QDialog):
    def __init__(self, open_page: Callable[[Path | None, str], None], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Hjelp")
        self.setObjectName("help")
        self._open_page = open_page
        self._target: tuple[Path | None, str] = (None, "")
        self.page = PageView()
        self.page.anchorClicked.connect(lambda _link: self._read())
        self.more = QPushButton()
        self.more.clicked.connect(self._read)
        close = QPushButton("Lukk")
        close.clicked.connect(self.close)
        for button in (self.more, close):
            button.setAutoDefault(False)
        buttons = QHBoxLayout()
        buttons.addWidget(self.more)
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.page, 1)
        layout.addLayout(buttons)
        self.resize(460, 520)

    def show_help(self, text: str, more: str, path: Path | None, name: str = "") -> None:
        """Vis teksten. Knappen ``more`` åpner dokumentasjonen på siden ``path``."""
        self._target = path, name
        self.more.setText(more)
        self.page.show_text(text)

    def _read(self) -> None:
        self._open_page(*self._target)
