"""Søk i objektene: feltet, treffene i listen, og treffene i kartet."""

from __future__ import annotations

import json
from collections.abc import Iterable

from qgis.core import (
    Qgis,
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsPointXY,
    QgsSettings,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas, QgsRubberBand
from qgis.PyQt.QtCore import QAbstractListModel, QEvent, QModelIndex, QSize, Qt, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...query import Finder, Hits, QueryError, Record
from ...session import Session
from ..keys import FieldKey
from ..view.layers import DocumentLayers, reference_system
from ..view.style import area_text
from .bulk_panel import BulkPanel

SETTING = "ardig/sok"
RECENT = 10
"""Antall søk som huskes."""
WAIT = 200
"""Millisekunder uten trykk før søket kjøres."""
COLOR = "#b5179e"
HINT = (
    "Skriv for eksempel «fulldyrka jord < 2 daa», «bonitet høy eller særs høy», "
    "«synbarhet > 0» eller «mangler opphav»."
)
KINDS = {"grenser": "Grense", "punkter": "Punkt"}


class Suggestions(QAbstractListModel):
    """Forslagene. Listen viser koden foran navnet, og navnet er det som settes inn i feltet."""

    def __init__(self, parent):
        super().__init__(parent)
        self._rows: list[tuple[str, str]] = []

    def fill(self, rows: list[tuple[str, str]]) -> None:
        """Det som settes inn, og det som vises."""
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and index.row() < len(self._rows):
            text, shown = self._rows[index.row()]
            return {Qt.ItemDataRole.EditRole: text, Qt.ItemDataRole.DisplayRole: shown}.get(role)
        return None


class SearchField(QLineEdit):
    """Et felt som foreslår det neste ordet. Enter går til det første treffet, og Esc tømmer feltet."""

    entered = pyqtSignal()
    listed = pyqtSignal()
    """Ctrl+Enter mens forslagene er åpne. Ellers får hurtigtasten i vinduet trykket."""
    left = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._options = Suggestions(self)
        self.suggestions = QCompleter(self._options, self)
        self.suggestions.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.suggestions.setWidget(self)
        self.finder: Finder | None = None
        self.setPlaceholderText("Spørring på objektene")
        self.setAccessibleName("Spørring på objektene")
        self.setClearButtonEnabled(True)
        self._start = 0
        """Plassen i teksten der forslaget skal stå."""
        self._typed = ""
        self._picking = False
        """Om brukeren har gått ned i forslagene med piltastene."""
        self.suggestions.popup().installEventFilter(self)
        self.suggestions.activated[str].connect(self._use)
        self.textEdited.connect(lambda _text: self.suggest())

    def suggest(self) -> None:
        """Vis forslag til det siste ordet, og de siste søkene når feltet er tomt."""
        popup, self._typed = self.suggestions.popup(), self.text()
        options: list[str] = []
        if self.finder and self.cursorPosition() == len(self._typed):
            try:
                self._start, options = self.finder.suggest(self._typed)
            except QueryError:
                pass
            if not self._typed.strip():
                self._start, options = 0, list(dict.fromkeys([*recent(), *options]))
        before = self._typed[: self._start]
        self._options.fill([(option, self.finder.shown(option, before) if self.finder else option) for option in options])
        if options:
            self._picking = False
            self.suggestions.complete()
            popup.setCurrentIndex(QModelIndex())  # Qt merker det første selv.
        else:
            popup.hide()

    def _use(self, option: str) -> None:
        self.setText(self._typed[: self._start] + option)

    def eventFilter(self, watched, event) -> bool:
        """Enter gjelder det som er skrevet, til brukeren har valgt et forslag med piltastene."""
        if event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._picking = True
            elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not self._picking:
                self.keyPressEvent(event)
                return True
        return False

    def event(self, event) -> bool:
        tab = event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Tab
        if tab and (popup := self.suggestions.popup()).isVisible():
            current = popup.currentIndex()
            self._use((current if current.isValid() else self._options.index(0)).data(Qt.ItemDataRole.EditRole))
            popup.hide()
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        popup, key = self.suggestions.popup(), event.key()
        choosing = popup.isVisible() and self._picking
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if choosing:
                event.ignore()  # Da setter listen inn forslaget.
                return
            popup.hide()
            held = event.modifiers() & Qt.KeyboardModifier.ControlModifier
            (self.listed if held else self.entered).emit()
        elif key == Qt.Key.Key_Escape:
            if popup.isVisible():
                event.ignore()
                return
            self.clear()
            self.left.emit()
        elif key == Qt.Key.Key_Down and not popup.isVisible():
            self.suggest()
        else:
            super().keyPressEvent(event)


class HitModel(QAbstractListModel):
    """Lager teksten til en linje først når den vises, for det kan være tusenvis av treff."""

    def __init__(self):
        super().__init__()
        self._records: list[Record] = []
        self._finder: Finder | None = None

    def fill(self, finder: Finder | None, records: list[Record]) -> None:
        self.beginResetModel()
        self._finder, self._records = finder, records
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._records)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self._records):
            return None
        record = self._records[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return describe(self._finder, record)
        if role == Qt.ItemDataRole.ToolTipRole:
            return "\n".join(
                f"{self._finder.title(name)}: {', '.join(self._finder.label(name, value) for value in values)}"
                for name, values in record.values.items()
                if values
            )
        return None


def describe(finder: Finder, record: Record) -> str:
    """Objektet på én linje: nummer, hva det er, og hvor stort."""
    first = next(iter(finder.codes), "")
    values = record.values.get(first)
    kind = finder.label(first, values[0]) if values else KINDS.get(record.kind) or record.object_type
    parts = [kind]
    if record.area is not None:
        parts.append(area_text(record.area))
    if record.length is not None:
        parts.append(f"{record.length * finder.unit:.1f} m".replace(".", ","))
    return f"{record.group.serial}: {', '.join(parts)}"


class HitLayers:
    """Treffene i kartet. Lagene er tomme, og tegnes ikke, når det ikke er noen."""

    def __init__(self, session: Session, layers: DocumentLayers):
        self._layers = layers
        self._parts: dict[str, QgsVectorLayer] = {}
        for geometry, symbol in (
            ("Point", QgsMarkerSymbol.createSimple({"color": "255,255,255,0", "outline_color": COLOR, "outline_width": "0.8", "size": "4.5"})),
            ("LineString", QgsLineSymbol.createSimple({"color": COLOR, "width": "1.3", "capstyle": "round"})),
            ("Polygon", QgsFillSymbol.createSimple({"color": "181,23,158,60", "outline_color": COLOR, "outline_width": "0.6"})),
        ):
            layer = QgsVectorLayer(geometry, "Treff", "memory")
            layer.setCrs(reference_system(session.document))
            layer.setRenderer(QgsSingleSymbolRenderer(symbol))
            self._parts[geometry] = layer

    @property
    def shown(self) -> list[QgsVectorLayer]:
        return [layer for layer in self._parts.values() if layer.featureCount()]

    def geometry(self, session: Session, record: Record) -> QgsGeometry | None:
        if record.kind in ("flater", "grenser"):
            geometry = self._layers.outline(record.index)
            return None if geometry.isNull() else geometry
        if record.place is None:
            return None
        north, east = session.document.to_world(record.place)
        return QgsGeometry.fromPointXY(QgsPointXY(float(east), float(north)))

    def fill(self, session: Session, records: Iterable[Record]) -> None:
        found: dict[str, list[QgsFeature]] = {name: [] for name in self._parts}
        names = {"flater": "Polygon", "grenser": "LineString"}
        for record in records:
            if geometry := self.geometry(session, record):
                feature = QgsFeature()
                feature.setGeometry(geometry)
                found[names.get(record.kind, "Point")].append(feature)
        for name, layer in self._parts.items():
            layer.dataProvider().truncate()
            layer.dataProvider().addFeatures(found[name])
            layer.updateExtents()
            layer.triggerRepaint()


class SearchPanel(QWidget):
    chosen = pyqtSignal(object)
    """Treffet brukeren vil gå til, som en ``Record``."""
    changed = pyqtSignal()
    """Treffene er andre enn før."""
    left = pyqtSignal()
    """Brukeren er ferdig med feltet, og tastene skal gjelde kartet igjen."""
    listed = pyqtSignal()
    """Treffene skal bli til en arbeidsliste."""

    def __init__(self, canvas: QgsMapCanvas):
        super().__init__()
        self._session: Session | None = None
        self._layers: DocumentLayers | None = None
        self._finder: Finder | None = None
        self._marked: HitLayers | None = None
        self._query = None
        self._bulk_button: QPushButton | None = None
        self.hits = Hits()
        self._current = QgsRubberBand(canvas, Qgis.GeometryType.Line)
        self._current.setStrokeColor(QColor(COLOR))
        self._current.setSecondaryStrokeColor(QColor(255, 255, 255))
        self._current.setWidth(5)

        self.field = SearchField()
        self.field.textChanged.connect(lambda _text: self._timer.start())
        self.field.entered.connect(self._enter)
        self.field.left.connect(self._leave)
        self.field.listed.connect(self.listed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(WAIT)
        self._timer.timeout.connect(self.search)
        self.title = QLabel()
        self.title.setObjectName("heading")
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(2)
        self._buttons.addWidget(self.title, 1)
        self.about = QLabel()
        self.about.setObjectName("muted")
        self.about.setWordWrap(True)
        self.about.setTextFormat(Qt.TextFormat.PlainText)
        self._model = HitModel()
        self.list = QListView()
        self.list.setObjectName("hits")
        self.list.setModel(self._model)
        self.list.setUniformItemSizes(True)
        self.list.setMinimumHeight(70)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.clicked.connect(self._choose)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.field)
        layout.addLayout(self._buttons)
        layout.addWidget(self.about)
        self.standard = QPushButton()
        self.standard.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.standard.setToolTip("En ferdig spørring fra spesifikasjonen")
        self.standard.clicked.connect(self._use_standard)
        self.standard.hide()
        layout.addWidget(self.standard)
        self._main = QPushButton()
        self._main.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._main.hide()
        layout.addWidget(self._main)
        self.bulk = BulkPanel()
        self.bulk.hide()
        self.bulk.closed.connect(self.close_bulk)
        layout.addWidget(self.bulk)
        layout.addWidget(self.list, 1)
        layout.addStretch()
        self.about.setText(HINT)

    def add_button(self, action) -> None:
        button = QToolButton()
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(18, 18))
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._buttons.addWidget(button)

    def add_main_button(self, action) -> None:
        """Knappen med tekst, som vises når det er treff."""
        self._main.setText(action.text())
        self._main.setToolTip(action.toolTip())
        self._main.clicked.connect(lambda: action.trigger())
        FieldKey(self._main, action)

    def add_bulk_button(self, action) -> None:
        """Knappen for å endre alle treffene, under hovedknappen."""
        self._bulk_button = QPushButton(action.text())
        self._bulk_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._bulk_button.setToolTip(action.toolTip())
        self._bulk_button.clicked.connect(lambda: action.trigger())
        self._bulk_button.hide()
        FieldKey(self._bulk_button, action)
        self.layout().insertWidget(self.layout().indexOf(self.bulk), self._bulk_button)

    def open_bulk(self) -> bool:
        """Vis skjemaet for alle treffene. False når det ikke er noen."""
        if self._timer.isActive():
            self.search()
        if not self.hits:
            return False
        self.field.suggestions.popup().hide()
        self.bulk.start(self._session, self.hits.records)
        self.bulk.show()
        self._fill()
        return True

    def close_bulk(self) -> None:
        self.bulk.hide()
        self._fill()

    @property
    def finder(self) -> Finder:
        """Objektene i filen som er åpen."""
        self._prepare()
        return self._finder

    def take_text(self) -> str | None:
        """Det som er søkt etter, når det har treff. Det huskes til neste gang."""
        self.field.suggestions.popup().hide()
        if self._timer.isActive():
            self.search()
        if not self.hits:
            return None
        text = self.field.text().strip()
        _remember(text)
        return text

    @property
    def layers(self) -> list[QgsVectorLayer]:
        """Kartlagene med treff."""
        return self._marked.shown if self._marked else []

    @property
    def searching(self) -> bool:
        return self._query is not None

    def open(self, session: Session, layers: DocumentLayers) -> None:
        self._session, self._layers = session, layers
        self._marked = HitLayers(session, layers)
        definition = session.specification.worklist if session.specification else None
        self.standard.setText(definition.name if definition else "")
        self._fill()

    def close_document(self) -> None:
        self.bulk.hide()
        self._timer.stop()
        self.field.blockSignals(True)
        self.field.clear()
        self.field.blockSignals(False)
        self.field.finder = self._finder = self._session = self._layers = self._query = self._marked = None
        self.standard.setText("")
        self._show([], HINT)

    def _use_standard(self) -> None:
        self.field.setText(self.standard.text())
        self.search()

    def start(self) -> None:
        """Gjør klar til å skrive. Det som står i feltet blir merket, så det er lett å bytte ut."""
        self._prepare()
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()
        if not self.field.text():
            self.field.suggest()

    def _prepare(self) -> None:
        # Objektene leses først når noen søker, så filen åpnes like raskt som før.
        if self._session and not self._finder:
            self._finder = Finder(self._session.document, self._session.specification)
            self.field.finder = self._finder

    def search(self) -> None:
        """Finn treffene for det som står i feltet."""
        self._timer.stop()
        text = self.field.text().strip()
        self.bulk.hide()  # Et nytt søk er et nytt utvalg.
        self._query = None
        if not text or not self._session:
            self._show([], HINT)
            return
        self._prepare()
        try:
            self._query = self._finder.parse(text)
        except QueryError as error:
            self._show([], f"{error}.")
            return
        self._show(self._finder.find(self._query), self._query.text)

    def update_document(self, changed: set[int]) -> None:
        """Dokumentet er endret, så noen av treffene kan være borte og andre nye."""
        if not self._finder:
            return
        self._finder.update(self._session.document, self._layers.areas)
        if not self._query:
            return
        before = {record.index for record in self.hits.records}
        self.hits.replace(self._finder.find(self._query))
        self._fill()
        now = {record.index for record in self.hits.records}
        if before != now or changed & now:
            self._marked.fill(self._session, self.hits.records)
            self.changed.emit()
        self._mark_current()

    def step(self, forward: bool = True) -> Record | None:
        """Gå til det neste eller forrige treffet."""
        if self._timer.isActive():
            self.search()
        if record := self.hits.step(forward):
            self._go(record)
        return record

    def _enter(self) -> None:
        text = self.field.text().strip()
        if self.step() is not None:
            _remember(text)
            self.left.emit()

    def _leave(self) -> None:
        self.search()
        self.left.emit()

    def _choose(self, index: QModelIndex) -> None:
        record = self.hits.records[index.row()]
        self.hits.visit(record)
        self._go(record)

    def _go(self, record: Record) -> None:
        self._mark_current()
        self.chosen.emit(record)

    def geometry(self, record: Record) -> QgsGeometry | None:
        return self._marked.geometry(self._session, record)

    def _show(self, records: list[Record], about: str) -> None:
        self.hits = Hits(records)
        self.about.setText(about)
        self._fill()
        if self._session:
            self._marked.fill(self._session, records)
        self._mark_current()
        self.changed.emit()

    def _fill(self) -> None:
        self._model.fill(self._finder, self.hits.records)
        if not self.hits:
            self.bulk.hide()
        elif not self.bulk.isHidden():
            self.bulk.set_records(self.hits.records)
        choosing = bool(self.hits) and self.bulk.isHidden()
        self.list.setVisible(choosing)
        self._main.setVisible(choosing)
        if self._bulk_button:
            self._bulk_button.setVisible(choosing)
        self.standard.setVisible(bool(self.standard.text()) and not self.field.text().strip())
        title = f"{len(self.hits)} treff" if self._query else ""
        if area := self.hits.area:
            title += f", {area_text(area, 2 if area < 100_000 else 0)}"
        self.title.setText(title)

    def _mark_current(self) -> None:
        """Marker treffet brukeren er på i listen. Flater får omrisset sitt når de blir valgt."""
        row = self.hits.row
        self._current.reset(Qgis.GeometryType.Line)
        self.list.selectionModel().clear()
        if row is None:
            return
        index = self._model.index(row)
        self.list.setCurrentIndex(index)
        self.list.scrollTo(index)
        record = self.hits.records[row]
        if record.kind == "grenser" and (geometry := self.geometry(record)):
            self._current.setToGeometry(geometry, self._layers.curves)


def recent() -> list[str]:
    """De siste søkene, det nyeste først."""
    try:
        saved = json.loads(QgsSettings().value(SETTING, "[]"))
    except (TypeError, ValueError):
        return []
    return [text for text in saved if isinstance(text, str)] if isinstance(saved, list) else []


def _remember(text: str) -> None:
    QgsSettings().setValue(SETTING, json.dumps(list(dict.fromkeys([text, *recent()]))[:RECENT]))
