"""Kopier egenskaper fra en annen gruppe: pek på den i kartet, og velg hva som skal med."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from qgis.core import Qgis, QgsGeometry, QgsPointXY
from qgis.gui import QgsMapCanvas, QgsMapMouseEvent, QgsMapTool, QgsRubberBand
from qgis.PyQt.QtCore import QPoint, Qt, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...copying import Copyable
from ...sosi import Group
from ..view.layers import DocumentLayers

SOURCE, INSIDE = QColor(13, 107, 98), QColor(13, 107, 98, 60)
"""Gruppen det kopieres fra. Det som er valgt, er blått."""
PATH = Qt.ItemDataRole.UserRole


def group_name(group: Group) -> str:
    """Gruppen slik den heter i filen, som «.KURVE 12»."""
    return f".{group.name} {group.serial}"


class CopyTool(QgsMapTool):
    """Pekeren viser hvilken gruppe det kopieres fra, og å dra flytter kartet."""

    picked = pyqtSignal(int)
    """Serienummeret til gruppen det ble klikket på."""
    message = pyqtSignal(str)
    left = pyqtSignal()

    def __init__(self, canvas: QgsMapCanvas, layers: DocumentLayers, find: Callable[[QgsPointXY], tuple[Group, QgsGeometry] | None]):
        """``find`` gir gruppen på et sted i kartet, og formen den har."""
        super().__init__(canvas)
        self._layers, self._find = layers, find
        self._start: QPoint | None = None
        self._over: int | None = None
        self._help = ""
        self._targets: list[int] = []
        self._band = QgsRubberBand(canvas, Qgis.GeometryType.Polygon)
        self._band.setStrokeColor(SOURCE)
        self._band.setFillColor(INSIDE)
        self._band.setWidth(4)
        self._band.setIcon(QgsRubberBand.IconType.ICON_CIRCLE)
        self._band.setIconSize(26)
        canvas.keyPressed.connect(self._key_pressed)

    def begin(self, target: str, serials: list[int], pointer: QgsPointXY | None) -> None:
        """``target`` er det som skal få egenskapene, og ``serials`` serienumrene."""
        self._targets = serials
        self._help = f"Klikk på flaten, grensen eller punktet {target} skal få egenskaper fra. Esc avbryter"
        self.canvas().setMapTool(self)
        self.canvas().setFocus()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.message.emit(self._help)
        if pointer is not None:
            self._point_at(pointer)

    def canvasPressEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.pixelPoint()

    def canvasMoveEvent(self, event: QgsMapMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.canvas().panAction(event)
        else:
            self._point_at(event.mapPoint())

    def canvasReleaseEvent(self, event: QgsMapMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        start, self._start = self._start, None
        if event.pixelPoint() != start:
            self.canvas().panActionEnd(event.pixelPoint())
        elif found := self._find(event.mapPoint()):
            self.picked.emit(found[0].serial)
        else:
            self.message.emit(self._help)

    def cancel(self) -> None:
        self._start = self._over = None
        self._band.reset(Qgis.GeometryType.Polygon)

    def deactivate(self) -> None:
        self.cancel()
        super().deactivate()

    def dispose(self) -> None:
        self.cancel()
        self.canvas().keyPressed.disconnect(self._key_pressed)
        self.canvas().scene().removeItem(self._band)
        self.deleteLater()

    def _key_pressed(self, event) -> None:
        if self.isActive() and event.key() == Qt.Key.Key_Escape:
            self.left.emit()

    def _point_at(self, point: QgsPointXY) -> None:
        found = self._find(point)
        if found and self._targets == [found[0].serial]:
            found = None  # Den kan ikke kopieres til seg selv.
        serial = found[0].serial if found else None
        if serial == self._over:
            return
        self._over = serial
        if found is None:
            self._band.reset(Qgis.GeometryType.Polygon)
            self.message.emit(self._help)
            return
        group, shape = found
        self._band.reset(shape.type())
        self._band.setToGeometry(shape, self._layers.surfaces)
        self.message.emit(f"Klikk for å kopiere fra {group_name(group)}")


class CopyDialog(QDialog):
    """Alle egenskapene på gruppen det kopieres fra, ved siden av det målet har nå."""

    def __init__(
        self, source: str, target: str, rows: list[Copyable], wanted: Mapping[str, bool], parent: QWidget | None = None
    ):
        """``wanted`` er det brukeren har slått av og på før. Ellers er klassen og det som er påkrevd, med."""
        super().__init__(parent)
        self.setObjectName("shortcuts")
        self.setWindowTitle("Kopier egenskaper")
        about = QLabel(f"Fra {source} til {target}. Det som er krysset av, blir kopiert.")
        about.setObjectName("muted")
        about.setWordWrap(True)
        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setHeaderLabels(["Egenskap", f"Fra {source}", f"{target[:1].upper()}{target[1:]} nå"])
        for row in rows:
            now = set(row.now)
            old = now.pop() if len(now) == 1 else "Flere verdier"
            text = f"Kan ikke kopieres: {row.obstacle}" if row.obstacle else old or "Mangler"
            item = QTreeWidgetItem([row.path, row.value, text])
            item.setData(0, PATH, row.path)
            for column in range(3):
                item.setToolTip(column, item.text(column))
            if row.obstacle:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
            else:
                on = wanted.get(row.path, row.usual)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.list.addTopLevelItem(item)
        header = self.list.header()
        header.setStretchLastSection(True)
        for column in (0, 1):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.list.itemChanged.connect(self._refresh)
        buttons = QDialogButtonBox()
        self.copy_button = buttons.addButton("Kopier", QDialogButtonBox.ButtonRole.AcceptRole)
        self.copy_button.setDefault(True)
        buttons.addButton("Avbryt", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        for widget in (about, self.list, buttons):
            layout.addWidget(widget)
        self.resize(760, 460)
        self._refresh()

    @property
    def choices(self) -> dict[str, bool]:
        """Egenskapene som kan kopieres, og om de er krysset av."""
        items = (self.list.topLevelItem(row) for row in range(self.list.topLevelItemCount()))
        return {
            item.data(0, PATH): item.checkState(0) == Qt.CheckState.Checked
            for item in items
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable
        }

    def _refresh(self, *_args) -> None:
        self.copy_button.setEnabled(any(self.choices.values()))
