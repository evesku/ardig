"""Overskriften et panel eller en visning flyttes med.

``panel`` har ``name``, ``toggle`` og ``hide``. ``panels`` har ``drag``, ``drop``, ``end_drag`` og ``move_menu``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qgis.PyQt.QtCore import QPoint, QSize, Qt
from qgis.PyQt.QtWidgets import QApplication, QHBoxLayout, QLabel, QToolButton, QWidget

from .common import ElidedLabel

LEAST_WIDTH = 270
HEADER = 30


class Header(QWidget):
    """Linjen øverst i et panel. Et klikk minimerer panelet, og et drag flytter det."""

    def __init__(self, panel: Any, panels: Any):
        super().__init__()
        self.setObjectName("panelheader")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(HEADER)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._panel, self._panels = panel, panels
        self._pressed: QPoint | None = None
        self._dragging = False
        name = QLabel(panel.name)
        name.setObjectName("heading")
        self.summary = ElidedLabel()
        self.summary.setObjectName("muted")
        self.fold = self._button("Minimer", panel.toggle)
        self.menu = self._button("Flytt eller skjul", self._open_menu)
        self.close_button = self._button("Skjul panelet", panel.hide)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(2)
        row.addWidget(self.fold)
        row.addWidget(name)
        row.addSpacing(6)
        row.addWidget(self.summary, 1)
        row.addWidget(self.menu)
        row.addWidget(self.close_button)
        for label in (name, self.summary):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def sizeHint(self) -> QSize:
        return QSize(LEAST_WIDTH, HEADER)  # Qt spør om denne, og ikke om den faste høyden.

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def _button(self, text: str, call: Callable[[], None]) -> QToolButton:
        button = QToolButton()
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(22, 22)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        button.setToolTip(text)
        button.setAccessibleName(f"{text}: {self._panel.name}")
        button.clicked.connect(lambda: call())
        return button

    def _open_menu(self) -> None:
        self._panels.move_menu(self._panel).popup(self.menu.mapToGlobal(QPoint(0, self.menu.height())))

    def contextMenuEvent(self, event) -> None:
        self._panels.move_menu(self._panel).popup(event.globalPos())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed, self._dragging = event.pos(), False

    def mouseMoveEvent(self, event) -> None:
        if self._pressed is None:
            return
        if not self._dragging:
            if (event.pos() - self._pressed).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            # Esc avbryter, og skal ikke nå verktøyet i kartet.
            self.grabKeyboard()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self._panels.drag(self._panel, self.mapTo(self.window(), event.pos()))

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._pressed is None:
            return
        if self._dragging:
            place = self._panels.drag(self._panel, self.mapTo(self.window(), event.pos()))
            self._stop()
            if place:
                self._panels.drop(self._panel, place)
        else:
            self._pressed = None
            self._panel.toggle()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._stop()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if self._dragging:
            self._stop()

    def _stop(self) -> None:
        self.releaseKeyboard()
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._pressed, self._dragging = None, False
        self._panels.end_drag()
