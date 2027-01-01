"""Kartlagene ved siden av SOSI-filen: bakgrunnskart fra WMS og WMTS, og støttelag fra filer."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsMapLayer,
    QgsPointXY,
    QgsProviderRegistry,
    QgsRasterLayer,
    QgsSettings,
    QgsStyle,
    QgsSymbolLayerUtils,
    QgsVectorLayer,
)
from qgis.gui import QgsGui, QgsMapCanvas, QgsProviderSublayersDialog, QgsRendererPropertiesDialog
from qgis.PyQt.QtCore import QCoreApplication, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..common import FittedList
from ..edge_picture import RELIEF_PROPERTY
from .nib import MINUTES, LoginDialog, LoginRejected, NibError, NibLogin
from .support import COLORS, FILTER, Found, LoadError, Support, Words, load, style_file

SOURCES, VISIBLE, OPACITY = "ardig/bakgrunnskart", "ardig/synlige", "ardig/dekkevne"
ORDER, OPACITIES, FOLDER = "ardig/rekkefolge", "ardig/dekkevne_lag", "ardig/mappe_lag"


@dataclass(frozen=True)
class Source:
    name: str
    uri: str = ""
    """Kilden slik QGIS skriver den. Tom for lagene som følger med."""
    provider: str = "wms"
    """Hvordan laget leses. ``sosi`` leses av ARDig, og resten av QGIS."""
    color: str = ""

    @property
    def key(self) -> str:
        """Skiller laget fra andre med samme navn."""
        return self.uri or self.name

    @property
    def from_file(self) -> bool:
        return self.provider != "wms"


NIB = Source("Norge i bilder")
SURFACES = Source("Flatene i filen", provider="")
"""Filen som er åpen. I listen står den med filnavnet. Lag over den tegnes oppå flatene, men under grensene."""
TERRAIN = Source("Terrengmodell (DTM)")
SURFACE_MODEL = Source("Overflatemodell (DOM)")
RELIEF = {TERRAIN: "dtm", SURFACE_MODEL: "dom"}
"""Skyggerelieff fra den nasjonale høydemodellen til Kartverket, som er åpen og uten innlogging."""
ECONOMIC = Source("Økonomisk kartverk")
"""Det skannede Økonomiske kartverket fra WMS-en til NIBIO."""
ECONOMIC_URL = "https://wms.nibio.no/cgi-bin/ok_raster"
ECONOMIC_LAYER = "ok_raster"
BUILT_IN = (*RELIEF, ECONOMIC)
"""Lagene som følger med, i tillegg til flybildet. De står alltid i listen."""
BASES = (NIB, *BUILT_IN)
"""Lagene som dekker hele kartet. Det som slås på med knapp eller tast, legges øverst av dem."""
RELIEF_URL = "https://wms.geonorge.no/skwms1/wms.hoyde"
KEYS = 9
"""Antall lag som kan slås av og på med talltastene."""
NO_FILE = "Ingen fil er åpen"
CHECK_INTERVAL = 60
"""Minste antall sekunder mellom hver gang tokenet kontrolleres fordi bilder mangler."""


class BackgroundPanel(QWidget):
    """Listen over kartlag. Et lag hentes først når det slås på.

    Listen huskes i innstillingene til QGIS, sammen med tilkoblingene der.
    """

    changed = pyqtSignal()
    file_toggled = pyqtSignal(bool)
    """Om filen som er åpen, skal vises."""
    file_chosen = pyqtSignal(object)
    """Stien til SOSI-filen brukeren vil digitalisere i."""
    message = pyqtSignal(str)

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self._canvas = canvas
        self._system = QgsCoordinateReferenceSystem()
        self._loaded: dict[Source, QgsRasterLayer | Support] = {}
        self._hidden = False
        """Om støttelagene er skjult med hurtigtasten."""
        self._parked: set[str] = set()
        """Kartene fra WMS og WMTS som sist ble slått av samlet."""
        self.dialog: QWidget | None = None
        self.login = NibLogin()
        self._renewal = QTimer(self)
        self._renewal.setSingleShot(True)
        self._renewal.timeout.connect(self.renew_token)
        self._checked = float("-inf")

        self._list = LayerList()
        self._add_file = QPushButton("Legg til fil …")
        self._add_file.setToolTip("GeoPackage, Shape, GeoJSON, GML, SOSI, GeoTIFF og andre filer QGIS kan lese")
        self._add_file.clicked.connect(self.choose_files)
        self._add = QPushButton("WMS/WMTS …")
        self._add.setToolTip("Legg til et kart fra WMS eller WMTS")
        self._add.clicked.connect(self.choose)
        self._style = QPushButton("Stil …")
        self._style.setToolTip("Velg farger og symboler for laget")
        self._style.clicked.connect(self.edit_style)
        self._remove = QPushButton("Fjern")
        self._remove.setToolTip("Ta laget ut av listen. Filen blir ikke slettet")
        self._remove.clicked.connect(self._remove_selected)
        self._geoid = QPushButton("GeoID …")
        self._geoid.setToolTip("Innlogging for Norge i bilder")
        self._geoid.clicked.connect(self.log_in)
        self._digitise = QPushButton("Bruk som digitaliseringsfil")
        self._digitise.setToolTip(
            "Digitaliser i SOSI-filen som er valgt i listen. Filen du jobber i nå, blir støttelag i stedet"
        )
        self._digitise.clicked.connect(lambda: self.file_chosen.emit(Path(self._current().uri)))
        settings = QgsSettings()
        self._opacity = _slider(settings.value(OPACITY, 40, type=int))
        self._opacity.valueChanged.connect(self._opacity_changed)
        self._layer_opacity = _slider(100)
        self._layer_opacity.valueChanged.connect(self._layer_opacity_changed)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)  # Panelet skal få plass uten å rulles, også med alle lagene i listen.
        layout.addWidget(self._list)
        layout.addWidget(self._digitise)
        for widgets in ((self._add_file, self._add), (self._style, self._remove, self._geoid)):
            row = QHBoxLayout()
            for widget in widgets:
                row.addWidget(widget, 1)
            layout.addLayout(row)
        for text, slider in (("Dekkevne for flatene", self._opacity), ("Dekkevne for laget", self._layer_opacity)):
            row = QHBoxLayout()
            row.addWidget(QLabel(text))
            row.addWidget(slider, 1)
            layout.addLayout(row)
        layout.addStretch(1)

        self._opacities: dict[str, int] = dict(_load(settings.value(OPACITIES, "[]")))
        visible = _load(settings.value(VISIBLE, "[]"))
        # Før støttelagene kom, var bare navnet og kilden lagret.
        added = [Source(name, uri, *rest) for name, uri, *rest in _load(settings.value(SOURCES, "[]"))]
        order = {key: number for number, key in enumerate(_load(settings.value(ORDER, "[]")))}
        sources = [SURFACES, NIB, *added, *(source for source in BUILT_IN if source.key in order)]
        sources.sort(key=lambda source: order.get(source.key, len(order)))
        # Et innebygd lag som ikke har vært i listen før, legges øverst av kartene bak filen.
        at = sources.index(SURFACES) + 1
        sources[at:at] = [source for source in BUILT_IN if source.key not in order]
        for source in sources:
            self._insert(self._list.count(), source, source.key in visible or not source.from_file and source.name in visible)
        self._list.itemChanged.connect(self._toggled)
        self._list.currentRowChanged.connect(self._refresh)
        self._list.reordered.connect(self._reordered)
        self._refresh()
        # Kartlaget sier ikke fra selv når bildene uteblir, det står bare i loggen.
        QgsApplication.messageLog().messageReceived[str, str, Qgis.MessageLevel].connect(self._logged)

    @property
    def layers(self) -> list[QgsMapLayer]:
        """Lagene som skal vises, øverste først."""
        return [*self.above, *self.below]

    @property
    def above(self) -> list[QgsMapLayer]:
        """Lagene som ligger oppå flatene."""
        return self._shown_layers(True)

    @property
    def below(self) -> list[QgsMapLayer]:
        """Lagene som ligger under flatene."""
        return self._shown_layers(False)

    @property
    def names(self) -> list[str]:
        """Navnene på lagene som vises."""
        return [source.name for source, _ in self._shown()]

    @property
    def rows(self) -> list[tuple[str, bool]]:
        """Navnet på hver linje i listen, og om den vises i kartet nå."""
        rows = []
        for number, (source, on) in enumerate(self._sources()):
            shown = on and (source == SURFACES or source in self._loaded) and not (self._hidden and _own(source))
            rows.append((self._list.item(number).text(), shown))
        return rows

    def toggle(self, row: int) -> bool:
        """Slå laget på denne linjen av eller på. False når linjen ikke finnes."""
        if row >= self._list.count():
            return False
        item = self._list.item(row)
        on = item.checkState() == Qt.CheckState.Checked
        if on and self._hidden and _own(item.data(Qt.ItemDataRole.UserRole)):
            self.hide_support(False)  # Laget er på, men skjult sammen med de andre støttelagene.
        else:
            item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)
        return True

    def is_on(self, source: Source) -> bool:
        """Om laget er slått på."""
        return any(on and other == source for other, on in self._sources())

    def toggle_base(self, source: Source) -> None:
        """Slå flybildet eller et annet innebygd lag av eller på. Slås det på, legges det over de andre."""
        if not self._ready():
            return
        sources = [other for other, _ in self._sources()]
        row = sources.index(source)
        if not self.is_on(source):
            top = min(sources.index(other) for other in BASES)
            if top < row:
                self._list.blockSignals(True)
                self._list.insertItem(top, self._list.takeItem(row))
                self._list.blockSignals(False)
                row = top
        self.toggle(row)

    @property
    def services_on(self) -> bool:
        """Om noen av kartene fra WMS og WMTS vises."""
        return not self._hidden and any(on and _service(source) for source, on in self._sources())

    def toggle_services(self) -> None:
        """Slå alle kartene brukeren har lagt til fra WMS og WMTS av eller på. Er det ingen, legger man til ett."""
        if not self._ready():
            return
        services = [(row, source, on) for row, (source, on) in enumerate(self._sources()) if _service(source)]
        if not services:
            self.choose()
            return
        lit = [(row, source) for row, source, on in services if on]
        if lit and self._hidden:
            self.hide_support(False)  # De er på, men skjult sammen med de andre støttelagene.
            return
        if lit:
            self._parked = {source.key for _, source in lit}
            rows, state = [row for row, _ in lit], Qt.CheckState.Unchecked
        else:
            parked = [row for row, source, _ in services if source.key in self._parked]
            rows, state = parked or [row for row, _, _ in services], Qt.CheckState.Checked
        for row in rows:
            self._list.item(row).setCheckState(state)

    def _ready(self) -> bool:
        if not self._system.isValid():
            self.message.emit("Åpne en fil med EUREF89 UTM for å vise bakgrunnskart")
        return self._system.isValid()

    @property
    def has_support(self) -> bool:
        """Om noen av støttelagene er slått på, også når de er skjult."""
        return any(on and source in self._loaded and _own(source) for source, on in self._sources())

    @property
    def hidden(self) -> bool:
        return self._hidden

    def hide_support(self, on: bool) -> None:
        """Skjul eller vis alle lagene brukeren har lagt til, uten å slå dem av."""
        self._hidden = on
        self.changed.emit()

    def found_at(self, place: QgsPointXY, reach: float, words: Words) -> Iterator[tuple[str, Found]]:
        """Hva støttelagene fra filer sier på dette stedet, det øverste først."""
        for source, loaded in self._shown():
            if isinstance(loaded, Support) and (found := loaded.at(place, self._system, reach, words)):
                yield source.name, found

    def _shown(self) -> list[tuple[Source, QgsRasterLayer | Support]]:
        return [
            (source, self._loaded[source])
            for source, on in self._sources()
            if on and source in self._loaded and not (self._hidden and _own(source))
        ]

    def _shown_layers(self, above: bool) -> list[QgsMapLayer]:
        order = [source for source, _ in self._sources()]
        middle = order.index(SURFACES)
        return [
            layer
            for source, loaded in self._shown()
            if (order.index(source) < middle) == above
            for layer in (loaded.layers if isinstance(loaded, Support) else [loaded])
        ]

    @property
    def surface_opacity(self) -> float:
        """Hvor mye flatene skal dekke. Uten kart under dekker de alt."""
        return self._opacity.value() / 100 if self.below else 1.0

    @property
    def file_shown(self) -> bool:
        """Om filen som er åpen, vises i kartet."""
        return self._file_item.checkState() == Qt.CheckState.Checked

    def show_file(self, on: bool) -> None:
        """Vis eller skjul filen, uten å si fra."""
        self._list.blockSignals(True)
        self._file_item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._list.blockSignals(False)

    def name_file(self, name: str) -> None:
        self._list.blockSignals(True)
        self._file_item.setText(name)
        self._list.blockSignals(False)

    @property
    def _file_item(self) -> QListWidgetItem:
        return self._list.item([source for source, _ in self._sources()].index(SURFACES))

    def open(self, system: QgsCoordinateReferenceSystem, name: str = NO_FILE) -> None:
        """Gjør klar kartene for en fil med dette navnet og koordinatsystemet."""
        self.close_layers()
        self.name_file(name)
        self._system = system
        if system.isValid():
            self._load_checked()
        self._refresh()
        self.changed.emit()

    def log_in(self) -> bool:
        """Spør om GeoID og passord. Svaret er True når innloggingen virker."""
        dialog = LoginDialog(self.login, self)
        accepted = dialog.exec() == LoginDialog.DialogCode.Accepted
        if not accepted:
            if not self.login.known and NIB in self._loaded:
                self._uncheck(NIB)
                self._remember()
                self.changed.emit()
            return False
        if self._loaded.pop(NIB, None):
            self._load_checked()
            self.changed.emit()
        if dialog.saved:
            self.message.emit("Logget inn på Norge i bilder")
        else:
            self.message.emit("Logget inn, men innloggingen ble ikke lagret og må gjøres på nytt neste gang")
        return True

    def renew_token(self) -> None:
        """Hent et nytt token, og bytt ut kartlaget som bruker det gamle."""
        if NIB not in self._loaded:
            return
        try:
            self.login.renew()
        except NibError as error:
            self.message.emit(f"{NIB.name}: {error}")
            if isinstance(error, LoginRejected):
                self._uncheck(NIB)
        else:
            del self._loaded[NIB]
            self._load_checked()
        self.changed.emit()

    def close_layers(self) -> None:
        self._renewal.stop()
        self._system = QgsCoordinateReferenceSystem()
        self._loaded.clear()
        self.show_file(True)  # En ny fil skal aldri være skjult når den åpnes.
        self.name_file(NO_FILE)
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

    def choose_files(self) -> None:
        folder = QgsSettings().value(FOLDER, "")
        files, _ = QFileDialog.getOpenFileNames(self.window(), "Legg til støttelag", folder, FILTER)
        if files:
            QgsSettings().setValue(FOLDER, str(Path(files[0]).parent))
        for file in files:
            self.add_file(Path(file))

    def add_file(self, file: Path) -> None:
        """Legg til lagene i filen. Har den flere, velger brukeren i dialogen fra QGIS."""
        if file.suffix.lower() == ".sos":
            self.add(file.stem, str(file), "sosi")
            return
        registry = QgsProviderRegistry.instance()
        found = registry.querySublayers(str(file), Qgis.SublayerQueryFlag.ResolveGeometryType)
        kinds = {"ogr": Qgis.LayerType.Vector, "gdal": Qgis.LayerType.Raster}
        parts = [
            part
            for part in found
            if kinds.get(part.providerKey()) == part.type()
            and (part.providerKey() == "gdal" or part.wkbType() != Qgis.WkbType.NoGeometry)
        ]
        if not parts:
            self.message.emit(f"{file.name} har ingen kartlag som kan leses")
            return
        several = len(parts) > 1
        if several:
            parts = self.choose_parts(file, parts)
        for part in parts:
            name = part.name() if several and part.name() else file.stem
            self.add(name, part.uri(), part.providerKey())

    def choose_parts(self, file: Path, parts: list) -> list:
        """Spør hvilke av lagene i filen som skal med."""
        types = [Qgis.LayerType.Vector, Qgis.LayerType.Raster]
        dialog = QgsProviderSublayersDialog(str(file), "", str(file), parts, types, self.window())
        dialog.setWindowTitle(f"Velg lag fra {file.name}")
        return dialog.selectedLayers() if dialog.exec() else []

    def add(self, name: str, uri: str, provider: str = "wms") -> None:
        """Legg til laget og slå det på. Vektordata legges oppå flatene, og bilder rett under."""
        sources = [source for source, _ in self._sources()]
        source = next((other for other in sources if other.key == uri), None)
        if source is None:
            used = [other.color for other in sources]
            color = min(COLORS, key=used.count) if provider in ("ogr", "sosi") else ""
            source = Source(name, uri, provider, color)
            self._insert(0 if color else sources.index(SURFACES) + 1, source, False)
        self._hidden = False
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == source:
                self._list.setCurrentRow(row)
                item.setCheckState(Qt.CheckState.Checked)

    def swap_file(self, path: Path, before: Path) -> None:
        """Ta støttelaget ``path`` ut av listen, og sett inn filen det ble jobbet i på plassen."""
        sources = [source for source, _ in self._sources()]
        chosen = next(source for source in sources if source.provider == "sosi" and Path(source.uri) == path)
        row = sources.index(chosen)
        self._list.blockSignals(True)
        self._list.takeItem(row)
        if not any(source.provider == "sosi" and Path(source.uri) == before for source in sources):
            self._insert(row, Source(before.stem, str(before), "sosi", chosen.color), True)
        self._list.setCurrentRow(row)  # Da bytter et nytt trykk tilbake.
        self._list.blockSignals(False)
        self._loaded.pop(chosen, None)
        self._remember()

    def edit_style(self) -> None:
        """Vis dialogen for symboler fra QGIS, og husk valget til neste gang."""
        source = self._current()
        support = self._loaded.get(source)
        if not isinstance(support, Support) or not isinstance(support.main, QgsVectorLayer):
            return
        dialog = QgsRendererPropertiesDialog(support.main, QgsStyle.defaultStyle(), False, self.window())
        dialog.setWindowTitle(f"Stil for {source.name}")
        dialog.setMapCanvas(self._canvas)
        if dialog.exec():
            self.save_style(source)

    def save_style(self, source: Source) -> None:
        layer, file = self._loaded[source].main, style_file(source.uri)
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            saved = layer.saveNamedStyle(str(file))[1]
        except OSError:
            saved = False
        if not saved:
            self.message.emit("Stilen kunne ikke lagres, og gjelder bare til ARDig lukkes")
        layer.triggerRepaint()
        self._show_symbols()
        self.changed.emit()

    def _current(self) -> Source | None:
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _insert(self, row: int, source: Source, visible: bool) -> None:
        item = QListWidgetItem(source.name)
        item.setData(Qt.ItemDataRole.UserRole, source)
        item.setToolTip(source.uri.split("|")[0] if source.from_file and source.uri else source.name)
        # Et lag kan slippes mellom andre, men ikke oppå dem.
        flags = item.flags() & ~Qt.ItemFlag.ItemIsDropEnabled
        if source == SURFACES:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            item.setText(NO_FILE)
            item.setToolTip(
                "Digitaliseringsfilen, som du jobber i. Dra lag over den for å vise dem oppå flatene, og under for å vise dem bak"
            )
            visible = True
        item.setFlags(flags | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked)
        self._list.insertItem(row, item)

    def _sources(self) -> list[tuple[Source, bool]]:
        items = map(self._list.item, range(self._list.count()))
        return [
            (item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked)
            for item in items
        ]

    def _uncheck(self, source: Source) -> None:
        self._loaded.pop(source, None)
        self._list.blockSignals(True)
        for row, (other, _) in enumerate(self._sources()):
            if other == source:
                self._list.item(row).setCheckState(Qt.CheckState.Unchecked)
        self._list.blockSignals(False)

    def _toggled(self, item: QListWidgetItem) -> None:
        source, on = item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked
        if source == SURFACES:
            self.file_toggled.emit(on)
            return
        if on and _own(source):
            self._hidden = False
        if source == NIB and on and not self.login.known and not self.log_in():
            self._uncheck(NIB)
        if self._system.isValid():
            self._load_checked()
        self._remember()
        self._refresh()
        self.changed.emit()

    def _load_checked(self) -> None:
        for source, on in self._sources():
            if not on or source == SURFACES or source in self._loaded:
                continue
            self.message.emit(f"Henter {source.name} …")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                QCoreApplication.processEvents()
                loaded, note = self._read(source)
            except (NibError, LoadError) as error:
                self._uncheck(source)
                self.message.emit(f"{source.name} kunne ikke hentes. {error}")
                continue
            finally:
                QApplication.restoreOverrideCursor()
            self._loaded[source] = loaded
            self._set_opacity(source)
            if source == NIB:
                self._renewal.start(int(MINUTES * 60_000 * 0.9))
            self.message.emit(f"Viser {source.name}" + (f". {note}" if note else ""))
        self._show_symbols()

    def _read(self, source: Source) -> tuple[QgsRasterLayer | Support, str]:
        """Laget, og noe brukeren må vite om det."""
        if source.from_file:
            support = load(source.uri, source.name, source.provider, source.color, self._system)
            return support, support.note
        if source == NIB:
            uri = self.login.uri_for(self._system)
        elif source == ECONOMIC:
            uri = economic_uri(self._system.authid())
        elif source in RELIEF:
            uri = relief_uri(RELIEF[source], self._system.authid())
        else:
            uri = source.uri
        layer = QgsRasterLayer(uri, source.name, "wms")
        if not layer.isValid():
            raise LoadError(layer.error().summary() or "Tjenesten svarte ikke")
        if source in RELIEF:
            layer.setCustomProperty(RELIEF_PROPERTY, True)
        return layer, ""

    def _set_opacity(self, source: Source) -> None:
        loaded = self._loaded.get(source)
        value = self._opacities.get(source.key)
        if loaded is not None and value is not None:
            for layer in loaded.layers if isinstance(loaded, Support) else [loaded]:
                layer.setOpacity(value / 100)
                layer.triggerRepaint()

    def _show_symbols(self) -> None:
        """Vis symbolet til laget foran navnet, når det bare har ett."""
        self._list.blockSignals(True)
        for row in range(self._list.count()):
            item = self._list.item(row)
            loaded = self._loaded.get(item.data(Qt.ItemDataRole.UserRole))
            renderer = loaded.main.renderer() if isinstance(loaded, Support) else None
            symbol = renderer.symbol() if renderer and renderer.type() == "singleSymbol" else None
            item.setIcon(QgsSymbolLayerUtils.symbolPreviewIcon(symbol, QSize(16, 16)) if symbol else QIcon())
        self._list.blockSignals(False)

    def _logged(self, text: str, tag: str, level: Qgis.MessageLevel) -> None:
        if tag != "WMS" or level == Qgis.MessageLevel.Info or not self._online:
            return
        # Tokenet slutter å virke når det er for gammelt, eller når maskinen får ny IP-adresse.
        if NIB in self._loaded and time.monotonic() - self._checked > CHECK_INTERVAL:
            self._checked = time.monotonic()
            QTimer.singleShot(0, self._check_token)
        else:
            self._report_missing()

    def _check_token(self) -> None:
        if self.login.token_works():
            self._report_missing()
        else:
            self.renew_token()

    def _report_missing(self) -> None:
        if self._online:
            self.message.emit("Bakgrunnskartet mangler bilder her. Sjekk nettet og tilgangen til tjenesten")

    @property
    def _online(self) -> bool:
        """Om noen av lagene som vises, hentes fra nettet."""
        return any(not source.from_file for source, _ in self._shown())

    def _remove_selected(self) -> None:
        source = self._current()
        self._list.takeItem(self._list.currentRow())
        self._loaded.pop(source, None)
        self._opacities.pop(source.key, None)
        if source.from_file:
            style_file(source.uri).unlink(missing_ok=True)
        self._remember()
        self._refresh()
        self.changed.emit()

    def _reordered(self) -> None:
        self._remember()
        self.changed.emit()

    def _opacity_changed(self, value: int) -> None:
        QgsSettings().setValue(OPACITY, value)
        self.changed.emit()

    def _layer_opacity_changed(self, value: int) -> None:
        source = self._current()
        self._opacities[source.key] = value
        QgsSettings().setValue(OPACITIES, json.dumps(list(self._opacities.items())))
        self._set_opacity(source)

    def _remember(self) -> None:
        sources = self._sources()
        settings = QgsSettings()
        added = [(s.name, s.uri, s.provider, s.color) for s, _ in sources if s.uri]
        settings.setValue(SOURCES, json.dumps(added))
        settings.setValue(VISIBLE, json.dumps([s.key for s, on in sources if on]))
        settings.setValue(ORDER, json.dumps([s.key for s, _ in sources]))
        settings.setValue(OPACITIES, json.dumps(list(self._opacities.items())))

    def _refresh(self, *_args) -> None:
        ready, source = self._system.isValid(), self._current()
        for widget in (self._list, self._add_file, self._add, self._geoid, self._opacity):
            widget.setEnabled(ready)
        self._remove.setEnabled(ready and source is not None and bool(source.uri))
        self._digitise.setEnabled(ready and source is not None and source.provider == "sosi")
        loaded = self._loaded.get(source)
        self._style.setEnabled(isinstance(loaded, Support) and isinstance(loaded.main, QgsVectorLayer))
        self._layer_opacity.setEnabled(loaded is not None)
        self._layer_opacity.blockSignals(True)
        self._layer_opacity.setValue(self._opacities.get(source.key, 100) if source else 100)
        self._layer_opacity.blockSignals(False)


def _load(text: str) -> list:
    try:
        return json.loads(text)
    except ValueError:
        return []


def relief_uri(model: str, system: str) -> str:
    """Kilden til skyggerelieffet, slik QGIS skriver den. ``model`` er ``dtm`` eller ``dom``."""
    # Tjenesten for sone 33 dekker hele landet, også i koordinatsystemene uten egen tjeneste.
    zone = {"EPSG:25832": "25832", "EPSG:25835": "25835"}.get(system, "25833")
    return _wms_uri(system, f"NHM_{model.upper()}_{zone}:skyggerelieff", f"{RELIEF_URL}-{model}-nhm-{zone}")


def economic_uri(system: str) -> str:
    """Kilden til Økonomisk kartverk, slik QGIS skriver den."""
    return _wms_uri(system, ECONOMIC_LAYER, ECONOMIC_URL)


def _wms_uri(system: str, layer: str, url: str) -> str:
    parts = {"crs": system, "format": "image/png", "layers": layer, "styles": "default", "url": url}
    # QGIS finner ikke kartet når kolonet i koordinatsystemet er kodet.
    return urlencode(parts, safe="/:", quote_via=quote)


def _own(source: Source) -> bool:
    """Om brukeren har lagt til laget selv."""
    return bool(source.uri)


def _service(source: Source) -> bool:
    """Om laget er et kart brukeren har lagt til fra WMS eller WMTS."""
    return _own(source) and not source.from_file


def _slider(value: int) -> QSlider:
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setRange(0, 100)
    slider.setValue(value)
    return slider


class NumberedRows(QStyledItemDelegate):
    """Setter nummeret på talltasten foran navnet."""

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        if index.row() < KEYS:
            option.text = f"{index.row() + 1}  {option.text}"


class LayerList(FittedList):
    """Lagene i rekkefølgen de tegnes, det øverste først. De flyttes ved å dra dem."""

    reordered = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setItemDelegate(NumberedRows(self))

    def dropEvent(self, event) -> None:
        super().dropEvent(event)
        self.reordered.emit()
