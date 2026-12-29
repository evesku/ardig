"""Navnet på filen i verktøylinjen."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt
from qgis.PyQt.QtGui import QAction, QPainter
from qgis.PyQt.QtWidgets import QLabel, QSizePolicy, QToolButton

from ..keys import KeyLabel


class FileLabel(QLabel):
    """Filnavnet midt i verktøylinjen, med et kryss som lukker filen. Navnet forkortes før knappene mister plassen."""

    CROSS = 20
    """Bredden på krysset."""

    def __init__(self, close: QAction):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.button = QToolButton(self)
        self.button.setObjectName("closefile")
        self.button.setDefaultAction(close)
        self.button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.button.setIconSize(QSize(14, 14))
        self.button.setFixedSize(self.CROSS, self.CROSS)
        self.button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.button.hide()
        self._key = KeyLabel(self, close)
        self._key.fit = self._place
        self._key.hide()

    def sizeHint(self) -> QSize:
        return QSize(60, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)
        self.button.setVisible(bool(text))
        self._place()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._place()

    def _shown(self) -> tuple[str, QRect]:
        """Teksten det er plass til, og hvor den står. Navnet og krysset står midt i feltet sammen."""
        metrics, room = self.fontMetrics(), self.width() - self.CROSS - 8
        text = metrics.elidedText(self.text(), Qt.TextElideMode.ElideMiddle, room)
        width = min(metrics.horizontalAdvance(text) + 2, room)
        return text, QRect((self.width() - width - self.CROSS) // 2, 0, width, self.height())

    def _place(self) -> None:
        _, place = self._shown()
        self.button.move(place.x() + place.width() + 2, (self.height() - self.CROSS) // 2)
        size = self._key.sizeHint()
        self._key.setGeometry(self.button.geometry().right() + 5, (self.height() - size.height()) // 2, size.width(), size.height())
        self._key.setVisible(bool(self.text()) and self._key.geometry().right() < self.width())

    def paintEvent(self, event) -> None:
        text, place = self._shown()
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(place, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.end()
