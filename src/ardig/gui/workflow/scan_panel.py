"""Et lite kart over hva som er sett når hele kartet skannes."""

from __future__ import annotations

from qgis.core import QgsRectangle
from qgis.PyQt.QtCore import QRectF, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor, QImage, QPainter, QPen
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from ...scan import Scan
from ..theme import LIGHT, Theme

HEIGHT = 150
MARGIN = 2


class Overview(QWidget):
    """Hele kartet, med det som er sett og ruten som vises nå."""

    clicked = pyqtSignal(float, float)
    """Nord og øst for stedet brukeren klikket på."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Klikk for å gå til et sted")
        self._scan: Scan | None = None
        self._image = QImage()
        self._view: QgsRectangle | None = None
        self._theme = LIGHT

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.show_scan(self._scan)

    def show_scan(self, scan: Scan | None) -> None:
        self._scan = scan
        if scan:
            image = QImage(scan.columns, scan.rows, QImage.Format.Format_ARGB32)
            image.fill(Qt.GlobalColor.transparent)
            missing, seen = QColor(self._theme.line).rgba(), QColor(self._theme.accent).rgba()
            for row, column in scan.cells:
                image.setPixel(column, row, seen if (row, column) in scan.seen else missing)
            self._image = image
        self.update()

    def show_view(self, view: QgsRectangle) -> None:
        self._view = QgsRectangle(view)
        self.update()

    def _place(self) -> tuple[float, float, float]:
        """Størrelsen på en celle i panelet, og hvor kartet begynner."""
        scan = self._scan
        scale = min((self.width() - 2 * MARGIN) / scan.columns, (self.height() - 2 * MARGIN) / scan.rows)
        return scale, (self.width() - scale * scan.columns) / 2, (self.height() - scale * scan.rows) / 2

    def paintEvent(self, event) -> None:
        scan = self._scan
        if not scan or not scan.rows:
            return
        scale, left, top = self._place()
        painter = QPainter(self)
        painter.drawImage(QRectF(left, top, scale * scan.columns, scale * scan.rows), self._image)
        if self._view:
            per_metre = scale / scan.size
            rectangle = QRectF(
                left + (self._view.xMinimum() - scan.west) * per_metre,
                top + (scan.north - self._view.yMaximum()) * per_metre,
                max(self._view.width() * per_metre, 4),
                max(self._view.height() * per_metre, 4),
            )
            painter.setPen(QPen(QColor(self._theme.text), 1.5))
            painter.drawRect(rectangle.intersected(QRectF(self.rect()).adjusted(1, 1, -1, -1)))
        painter.end()

    def mousePressEvent(self, event) -> None:
        if self._scan and self._scan.rows and event.button() == Qt.MouseButton.LeftButton:
            scale, left, top = self._place()
            at = event.pos()
            per_pixel = self._scan.size / scale
            self.clicked.emit(self._scan.north - (at.y() - top) * per_pixel, self._scan.west + (at.x() - left) * per_pixel)


class ScanPanel(QWidget):
    def __init__(self):
        super().__init__()
        title = QLabel("Hele kartet")
        title.setObjectName("heading")
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(2)
        self._buttons.addWidget(title, 1)
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.overview = Overview()
        self._footer = QHBoxLayout()
        self._footer.addWidget(self.status, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(self._buttons)
        layout.addWidget(self.overview)
        layout.addLayout(self._footer)
        layout.addStretch()
        self.fill(None)

    def add_button(self, action, below: bool = False) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        (self._footer if below else self._buttons).addWidget(button)

    def fill(self, scan: Scan | None) -> None:
        self.overview.setVisible(scan is not None)
        self.overview.show_scan(scan)
        if scan is None:
            self.status.setText("Gå gjennom hele kartet i målestokken det har nå.")
        elif scan.seen >= scan.cells:
            self.status.setText("Hele kartet er sett")
        else:
            # Aldri 100 % før alt er sett.
            self.status.setText(f"{int(scan.share * 100)} % av kartet er sett")
