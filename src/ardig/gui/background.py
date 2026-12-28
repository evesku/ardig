"""Bakgrunnskart fra WMS og WMTS, som ligger under flatene."""

from __future__ import annotations

import json
from dataclasses import dataclass

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsRasterLayer,
    QgsSettings,
)
from qgis.gui import QgsGui, QgsMapCanvas
from qgis.PyQt.QtCore import QCoreApplication, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .panels import FittedList

SOURCES, VISIBLE, OPACITY = "ardig/bakgrunnskart", "ardig/synlige", "ardig/dekkevne"
KARTVERKET = "https://cache.kartverket.no/v1/wmts/1.0.0/WMTSCapabilities.xml"
TILE_SETS = {"EPSG:25832": "utm32n", "EPSG:25833": "utm33n", "EPSG:25835": "utm35n"}


@dataclass(frozen=True)
class Source:
    name: str
    uri: str = ""
    """Kilden slik QGIS skriver den. Tom for kartene fra Kartverket."""
    layer: str = ""
    """Laget hos Kartverket. Flisene velges i samme UTM-sone som filen."""

    def uri_for(self, system: QgsCoordinateReferenceSystem) -> str:
        if self.uri:
            return self.uri
        code = system.authid() if system.authid() in TILE_SETS else "EPSG:25833"
        return (
            f"crs={code}&format=image/png&layers={self.layer}&styles=default"
            f"&tileMatrixSet={TILE_SETS[code]}&url={KARTVERKET}"
        )


BUILT_IN = (
    Source("Kartverket, gråtone", layer="topograatone"),
    Source("Kartverket, farger", layer="topo"),
)


class BackgroundPanel(QWidget):
    """Listen over bakgrunnskart. Et kart hentes først når det slås på.

    Listen huskes i innstillingene til QGIS, sammen med tilkoblingene der.
    """

    changed = pyqtSignal()
    message = pyqtSignal(str)

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self._canvas = canvas
        self._system = QgsCoordinateReferenceSystem()
        self._loaded: dict[Source, QgsRasterLayer] = {}
        self.dialog: QWidget | None = None

        self._list = FittedList()
        self._add = QPushButton("Legg til WMS/WMTS …")
        self._add.clicked.connect(self.choose)
        self._remove = QPushButton("Fjern")
        self._remove.clicked.connect(self._remove_selected)
        self._opacity = QSlider(Qt.Orientation.Horizontal)
        self._opacity.setRange(0, 100)
        self._opacity.setValue(QgsSettings().value(OPACITY, 40, type=int))
        self._opacity.valueChanged.connect(self._opacity_changed)

        buttons = QHBoxLayout()
        buttons.addWidget(self._add, 1)
        buttons.addWidget(self._remove)
        opacity = QHBoxLayout()
        opacity.addWidget(QLabel("Dekkevne for flatene"))
        opacity.addWidget(self._opacity, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        layout.addWidget(self._list)
        layout.addLayout(buttons)
        layout.addLayout(opacity)

        settings = QgsSettings()
        visible = _load(settings.value(VISIBLE, "[]"))
        added = [Source(name, uri) for name, uri in _load(settings.value(SOURCES, "[]"))]
        for source in (*BUILT_IN, *added):
            self._append(source, source.name in visible)
        self._list.itemChanged.connect(self._toggled)
        self._list.currentRowChanged.connect(self._refresh)
        self._refresh()
        # Kartlaget sier ikke fra selv når bildene uteblir, det står bare i loggen.
        QgsApplication.messageLog().messageReceived[str, str, Qgis.MessageLevel].connect(self._logged)

    @property
    def layers(self) -> list[QgsRasterLayer]:
        """Kartene som skal vises, øverste først."""
        return [self._loaded[s] for s, on in self._sources() if on and s in self._loaded]

    @property
    def surface_opacity(self) -> float:
        """Hvor mye flatene skal dekke. Uten bakgrunnskart dekker de alt."""
        return self._opacity.value() / 100 if self.layers else 1.0

    def open(self, system: QgsCoordinateReferenceSystem) -> None:
        """Gjør klar kartene for en fil med dette koordinatsystemet."""
        self.close_layers()
        self._system = system
        self._refresh()
        if system.isValid():
            self._load_checked()
        self.changed.emit()

    def close_layers(self) -> None:
        self._system = QgsCoordinateReferenceSystem()
        self._loaded.clear()
        self._refresh()

    def choose(self) -> None:
        """Vis dialogen fra QGIS, med tilkoblingene som er lagret der."""
        provider = QgsGui.sourceSelectProviderRegistry().providerByName("wms")
        dialog = provider.createDataSourceWidget(self, Qt.WindowType.Dialog)
        dialog.setMapCanvas(self._canvas)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Legg til WMS/WMTS")
        # Det nyere signalet addLayer får QGIS 3.34 til å krasje når Python lytter på det.
        dialog.addRasterLayer.connect(lambda uri, name, _provider: self.add(name, uri))
        dialog.show()
        self.dialog = dialog

    def add(self, name: str, uri: str) -> None:
        source = Source(name, uri)
        if source not in [other for other, _ in self._sources()]:
            self._append(source, False)
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == source:
                item.setCheckState(Qt.CheckState.Checked)

    def _append(self, source: Source, visible: bool) -> None:
        item = QListWidgetItem(source.name)
        item.setData(Qt.ItemDataRole.UserRole, source)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
        self._list.addItem(item)

    def _sources(self) -> list[tuple[Source, bool]]:
        items = map(self._list.item, range(self._list.count()))
        return [
            (item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked)
            for item in items
        ]

    def _toggled(self, _item: QListWidgetItem) -> None:
        if self._system.isValid():
            self._load_checked()
        self._remember()
        self.changed.emit()

    def _load_checked(self) -> None:
        for row, (source, on) in enumerate(self._sources()):
            if not on or source in self._loaded:
                continue
            self.message.emit(f"Henter {source.name} …")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                QCoreApplication.processEvents()
                layer = QgsRasterLayer(source.uri_for(self._system), source.name, "wms")
            finally:
                QApplication.restoreOverrideCursor()
            if layer.isValid():
                self._loaded[source] = layer
                self.message.emit(f"Viser {source.name}")
                continue
            self._list.blockSignals(True)
            self._list.item(row).setCheckState(Qt.CheckState.Unchecked)
            self._list.blockSignals(False)
            reason = layer.error().summary() or "Tjenesten svarte ikke"
            self.message.emit(f"{source.name} kunne ikke hentes. {reason}")

    def _logged(self, text: str, tag: str, level: Qgis.MessageLevel) -> None:
        if tag == "WMS" and level != Qgis.MessageLevel.Info and self.layers:
            self.message.emit("Bakgrunnskartet mangler bilder her. Sjekk nettet og tilgangen til tjenesten")

    def _remove_selected(self) -> None:
        item = self._list.takeItem(self._list.currentRow())
        self._loaded.pop(item.data(Qt.ItemDataRole.UserRole), None)
        self._remember()
        self._refresh()
        self.changed.emit()

    def _opacity_changed(self, value: int) -> None:
        QgsSettings().setValue(OPACITY, value)
        self.changed.emit()

    def _remember(self) -> None:
        sources = self._sources()
        settings = QgsSettings()
        settings.setValue(SOURCES, json.dumps([(s.name, s.uri) for s, _ in sources if s.uri]))
        settings.setValue(VISIBLE, json.dumps([s.name for s, on in sources if on]))

    def _refresh(self, *_args) -> None:
        ready = self._system.isValid()
        for widget in (self._list, self._add, self._opacity):
            widget.setEnabled(ready)
        item = self._list.currentItem()
        own = item is not None and bool(item.data(Qt.ItemDataRole.UserRole).uri)
        self._remove.setEnabled(ready and own)


def _load(text: str) -> list:
    try:
        return json.loads(text)
    except ValueError:
        return []
