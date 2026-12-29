"""Hovedvinduet: kart, tegnforklaring og knapper."""

from __future__ import annotations

import gc
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path

from qgis.core import Qgis, QgsLabelingEngineSettings, QgsPointXY, QgsProject, QgsRectangle, QgsSettings
from qgis.gui import QgsCredentialDialog, QgsMapCanvas, QgsRubberBand, QgsVertexMarker
from qgis.PyQt.QtCore import QEvent, QRect, QSize, Qt, QTimer
from qgis.PyQt.QtGui import QAction, QColor, QKeySequence, QPainter
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QToolButton,
    QWidget,
)

from ..evaluation import FAILURES, ToolRun, affected_groups
from ..details import detail, leaf, optional_properties, parsed, required_properties
from ..extensions import ExtensionError, Registry, ToolResult, load_registry
from ..rules import AllowedCombinations, FreeText, Specification, object_value
from ..merge import neighbours
from ..properties import free_text, with_initials
from ..query import QueryError, Record
from ..scan import Scan, Tile
from ..session import Session
from ..sosi import Document, Group, SosiError
from ..topology import CURVES, is_area_point, surface_area
from ..worklist import SavedLists, Worklist
from .background import KEYS, BackgroundPanel
from .backup import Backup, BackupKeeper, abandoned
from .common import REACH, reason
from .compare_panel import ComparePanel
from .docks import LEFT, RIGHT, Panels
from .extension_tools import ExtensionTools
from .island_tool import IslandTool
from .keys import FieldKey, KeyLabel, KeyLine, show_keys
from .layers import DocumentLayers, reference_system
from .line_tool import LineTool, SurfaceTool
from .loose_tools import BoundaryTool, PointTool
from .merge_tool import MergeTool
from .move_tool import ON_LINE, MoveTool
from .panels import PROPERTIES, Fold, Legend, LegendBox, MapButtons, PropertiesPanel, SurfacePanel
from .redraw_tool import RedrawTool
from .redrawing import Redrawing
from .quick_classes import COUNT, Class, QuickClasses
from .progress import read_progress, write_progress
from .registration_panel import RegistrationPanel
from .relief_panel import ReliefPanel
from .remarks_panel import RemarksPanel
from .scan_panel import ScanPanel
from .search_panel import SearchPanel
from .shortcuts import ShortcutDialog, Shortcuts
from .split_tool import SplitTool
from .street_view import StreetView
from .style import AREA_TYPES, FYSAK_CANVAS, LABEL_CANDIDATES, VERTEX_SCALE, area_text
from .support import LayerBox, SupportBox, Words
from .theme import DARK, LIGHT, apply, icon, stylesheet
from .topology_panel import TopologyPanel
from .vertices import VertexFinder
from .worklist_panel import WorklistPanel

FILTER = "SOSI (*.sos *.SOS);;Alle filer (*)"
LABELS, VERTICES, REMARKS = "ardig/arealtall", "ardig/punkter", "ardig/merknader"
SIGNS, TEXTS = "ardig/signaturer", "ardig/strenger"
THEME, LEGEND = "ardig/tema", "ardig/tegnforklaring"
SUPPORT_INFO = "ardig/stottelag_under_pekeren"
SUPPORT_WAIT = 80
"""Millisekunder pekeren må stå stille før støttelagene leses."""
FILE_ROOM = 80
"""Ekstra plass til filnavnet før knappene får tekst."""
SHORT = {"Vis uten flater": "Uten flater", "Støttelag under pekeren": "Støttelaginfo"}
"""Kortere navn på knappene, der linjen sier resten."""
ALTERNATIVES = {"zoom_inn": "PgUp", "zoom_ut": "PgDown"}
"""Taster som virker i tillegg til den brukeren kan velge."""
START = "Åpne en SOSI-fil for å begynne"


CLOSEST = 1000
"""Nærmeste målestokk når kartet går til en flate."""
FAR = 5000
"""Fjerneste målestokk når kartet går til et punkt."""
FIT, SMALLEST = 1.3, 0.2
"""Plassen rundt en flate i arbeidslisten, og hvor lite av kartet den kan fylle før det zoomer inn."""
WORKLISTS, SCAN = "arbeidslister", "skanning"
"""Navnene i filen med fremdriften."""
NO_LIST = "Ingen arbeidsliste ennå. Søk med Ctrl+F, og trykk på «Lag arbeidsliste»"
OLD_WORKLIST = "arbeidsliste"
"""Godkjenningene fra da alle filer hadde den samme arbeidslisten."""
OBJECTS = {"flater": "Flate", "grenser": "Grense"}


@contextmanager
def _without_cleanup() -> Iterator[None]:
    """Pythons minneopprydding leter gjennom alt som er lest hver gang den kjører, og finner ingenting."""
    gc.disable()
    try:
        yield
    finally:
        gc.enable()


class Window(QMainWindow):
    def __init__(self, extensions: Iterable[Path] = ()):
        super().__init__()
        theme = DARK if QgsSettings().value(THEME, LIGHT.name) == DARK.name else LIGHT
        # Knapper som lages før skriften er satt, kan beholde størrelsen fra systemet.
        apply(QApplication.instance(), theme)
        self.session: Session | None = None
        self._layers: DocumentLayers | None = None
        self._finder: VertexFinder | None = None
        self._tool: MoveTool | None = None
        self._split_tool: SplitTool | None = None
        self._merge_tool: MergeTool | None = None
        self._redraw_tool: RedrawTool | None = None
        self._island_tool: IslandTool | None = None
        self._boundary_tool: BoundaryTool | None = None
        self._point_tool: PointTool | None = None
        self._pointer: QgsPointXY | None = None
        self._editing = False
        self._registry, errors = load_registry()
        self._backup = BackupKeeper(self)

        self.canvas = QgsMapCanvas(self)
        self.canvas.enableAntiAliasing(True)
        self.canvas.setFrameShape(QFrame.Shape.NoFrame)
        # Bakgrunnskartet skal ikke hentes på nytt når en grense flyttes.
        self.canvas.setCachingEnabled(True)
        self.canvas.setParallelRenderingEnabled(True)
        self._redrawing = Redrawing(self.canvas)
        self.resize(1280, 820)

        bar = self._bar = self.addToolBar("Fil og redigering")
        bar.setObjectName("verktoylinje")  # Navnet i oppsettet som huskes.
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._open = bar.addAction("Åpne", self._choose_file)
        self._save = bar.addAction("Lagre som", self.save)
        bar.addSeparator()
        self._undo = bar.addAction("Angre", self.undo)
        self._redo = bar.addAction("Gjør om", self.redo)
        bar.addSeparator()
        self._split = bar.addAction("Del flate", self._split_changed)
        self._split.setCheckable(True)
        self._split.setToolTip("Tegn en linje over en flate for å dele den")
        self._merge = bar.addAction("Slå sammen", self._merge_changed)
        self._merge.setCheckable(True)
        self._merge.setToolTip("Utvid den valgte flaten, eller den under pekeren, med naboen du klikker på")
        self._redraw = bar.addAction("Tegn om", self._redraw_changed)
        self._redraw.setCheckable(True)
        self._redraw.setToolTip("Tegn en ny grense over den gamle. Den kan gå forbi punkter der flere grenser møtes")
        self._island = bar.addAction("Ny flate", self._island_changed)
        self._island.setCheckable(True)
        self._island.setToolTip("Tegn en ny flate. Den kan gå over flere som finnes")
        self._boundary = bar.addAction("Ny grense", self._boundary_changed)
        self._boundary.setCheckable(True)
        self._boundary.setToolTip("Tegn en grense der flatene ikke er dannet")
        self._new_point = bar.addAction("Nytt punkt", self._new_point_changed)
        self._new_point.setCheckable(True)
        self._new_point.setToolTip("Sett et punkt med klassen til området, der flatene ikke er dannet")
        self._form = bar.addAction("Dann flater", self._form_or_dissolve)
        self._close = QAction("Lukk fil", self, triggered=lambda: self.close_file())
        self._close.setToolTip("Lukk filen uten å avslutte ARDig")
        self._close.setAutoRepeat(False)
        self.addAction(self._close)
        self._file = FileLabel(self._close)
        self._file.setObjectName("file")
        bar.addWidget(self._file)
        self._plain = QAction("Bare grenser", self, triggered=lambda: self._plain_changed())
        self._plain.setCheckable(True)
        self._plain.setToolTip("Skjul flater, punkter og symboler, så bare svarte grenser ligger over flybildet")
        self._labels = QAction("Arealtall", self, triggered=lambda: self._labels_changed())
        self._labels.setCheckable(True)
        self._labels.setChecked(QgsSettings().value(LABELS, True, type=bool))
        self._vertices = QAction("Punkter", self, triggered=lambda: self._vertices_changed())
        self._vertices.setCheckable(True)
        self._vertices.setChecked(QgsSettings().value(VERTICES, True, type=bool))
        self._vertices.setToolTip(f"Vis punktene på grensene når kartet er nærmere enn 1:{VERTEX_SCALE}")
        self._remarks = QAction("Merknader", self, triggered=lambda: self._remarks_changed())
        self._remarks.setCheckable(True)
        self._remarks.setChecked(QgsSettings().value(REMARKS, True, type=bool))
        self._compare_action = QAction("Sammenlign", self, triggered=lambda: self._compare_changed())
        self._compare_action.setCheckable(True)
        self._compare_action.setToolTip("Vis eldre og nyere flybilder ved siden av kartet")
        self._extensions_action = bar.addAction("Utvidelser")
        self._keys_action = bar.addAction("Hurtigtaster", self._edit_shortcuts)
        self._theme_action = bar.addAction("Bytt mellom lyst og mørkt", self._switch_theme)
        for action in (self._extensions_action, self._keys_action, self._theme_action):
            bar.widgetForAction(action).setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        self._zoom_in = QAction("Zoom inn", self, triggered=lambda: self.canvas.zoomIn())
        self._zoom_out = QAction("Zoom ut", self, triggered=lambda: self.canvas.zoomOut())
        self._zoom = QAction("Vis alt", self, triggered=lambda: self._zoom_to_all())
        self._next = QAction("Neste merknad", self, triggered=lambda: self._step_remark(True))
        self._previous = QAction("Forrige merknad", self, triggered=lambda: self._step_remark(False))
        self._delete = QAction("Slett", self, triggered=lambda: self._delete_chosen())
        self._delete.setToolTip("Slett grensen eller punktet som er valgt, der flatene ikke er dannet")
        self._delete.setAutoRepeat(False)
        self.addActions([self._next, self._previous, self._delete])
        self._search_action = QAction("Søk", self, triggered=lambda: self._start_search())
        self._search_action.setToolTip("Finn flater, grenser og punkter etter egenskaper og størrelse")
        self._next_hit = QAction("Neste treff", self, triggered=lambda: self._step_hit(True))
        self._previous_hit = QAction("Forrige treff", self, triggered=lambda: self._step_hit(False))
        self._select_hits = QAction("Velg alle treff", self, triggered=lambda: self._select_all_hits())
        self._select_hits.setToolTip("Velg alle flatene i treffene, så du kan endre dem samlet")
        self.addActions([self._search_action, self._next_hit, self._previous_hit, self._select_hits])
        self._relief_action = QAction("3D", self, triggered=lambda: self._relief_changed())
        self._relief_action.setCheckable(True)
        self._relief_action.setAutoRepeat(False)
        self._relief_action.setToolTip("Vis kartet i 3D, over terrenget fra Kartverket")
        self._street_action = QAction("Street View", self, triggered=lambda: self._street.use(self._pointer))
        self._street_action.setCheckable(True)
        self._street_action.setAutoRepeat(False)
        self._street_action.setToolTip(
            "Åpne Google Street View i nettleseren, der pekeren er. Fra knappen klikker du i kartet etterpå"
        )
        self._street = StreetView(self.canvas, self._street_action)
        self._street.message.connect(self.statusBar().showMessage)
        buttons = MapButtons(self.canvas)
        self._legend_action = QAction("Tegnforklaring", self, triggered=lambda: self._legend_changed())
        self._legend_action.setCheckable(True)
        self._legend_action.setChecked(QgsSettings().value(LEGEND, False, type=bool))
        self._info_action = QAction("Støttelag under pekeren", self, triggered=lambda: self._info_changed())
        self._info_action.setCheckable(True)
        self._info_action.setChecked(QgsSettings().value(SUPPORT_INFO, True, type=bool))
        self._info_action.setToolTip("Vis hva støttelagene sier der pekeren er")
        self._hide_support = QAction("Skjul støttelag", self, triggered=lambda: self._support_hidden())
        self._hide_support.setCheckable(True)
        self._hide_support.setToolTip("Skjul og vis lagene du har lagt til, uten å slå dem av")
        self._hide_file = QAction("Skjul filen", self, triggered=lambda: self._file_hidden(self._hide_file.isChecked()))
        self._hide_file.setCheckable(True)
        self._hide_file.setToolTip("Skjul og vis filen du jobber i. Den kan ikke endres mens den er skjult")
        self._pick_layers = QAction("Slå kartlag av og på med tall", self, triggered=lambda: self._layer_keys_changed())
        self._pick_layers.setCheckable(True)
        self._pick_layers.setToolTip("La 1 til 9 slå lagene i «Kartlag» av og på, i stedet for å sette klassen")
        self._layer_actions = [
            QAction(f"Kartlag {number}", self, triggered=partial(self._toggle_layer, number - 1))
            for number in range(1, KEYS + 1)
        ]
        for number, action in enumerate(self._layer_actions, 1):
            action.setShortcut(QKeySequence(str(number)))
            action.setAutoRepeat(False)
            action.setEnabled(False)  # Ellers kolliderer de med hurtigklassene.
        self.addActions([self._hide_support, self._hide_file, self._pick_layers, *self._layer_actions])
        self._unformed = QAction("Vis uten flater", self, triggered=lambda: self._unformed_changed())
        self._unformed.setCheckable(True)
        self._unformed.setToolTip("Bytt mellom flatene og visningen fra FYSAK, med grenser og signaturer. Dataene endres ikke")
        self._signs = QAction("Signaturer", self, triggered=lambda: self._signs_changed())
        self._signs.setCheckable(True)
        self._signs.setChecked(QgsSettings().value(SIGNS, True, type=bool))
        self._signs.setToolTip("Vis signaturen midt i hver flate, der det er plass til den")
        self._texts = QAction("Strenger", self, triggered=lambda: self._texts_changed())
        self._texts.setCheckable(True)
        self._texts.setChecked(QgsSettings().value(TEXTS, True, type=bool))
        self._texts.setToolTip("Vis friteksten i hver flate, der det er plass til den. Ellers viser en lilla farge at den finnes")
        for action in (self._zoom_in, self._zoom_out, self._zoom):
            buttons.add(action)
        self._views = (
            (self._plain, self._unformed),
            (self._signs, self._labels, self._texts, self._vertices, self._remarks),
            (self._info_action, self._legend_action),
            (self._compare_action, self._relief_action, self._street_action),
        )
        """Alt som bare endrer det som vises: måten flatene vises på, det som står i dem, forklaringer og bilder ved siden av."""
        self._add_view_bar()
        self._legend = Legend()
        self._legend_box = LegendBox(self.canvas, buttons, self._legend)
        self._legend_box.setVisible(self._legend_action.isChecked())

        self._forward = QAction("Neste i arbeidslisten", self, triggered=lambda: self._step_forward())
        self._forward.setToolTip("Gå til den neste i arbeidslisten, eller til den neste ruten i skanningen")
        self._forward.setAutoRepeat(False)
        self._back = QAction("Forrige i arbeidslisten", self, triggered=lambda: self._step_back())
        self._back.setToolTip("Gå til den forrige i arbeidslisten, eller til den forrige ruten i skanningen")
        self._approve = QAction("Godkjenn", self, triggered=lambda: self._approve_chosen())
        self._approve.setCheckable(True)
        self._approve.setToolTip("Godkjenn det som er valgt i arbeidslisten, eller fjern godkjenningen")
        self._make_list = QAction("Lag arbeidsliste", self, triggered=lambda: self._list_hits())
        self._make_list.setToolTip("Gå gjennom treffene ett etter ett, med Neste og Forrige")
        self._restart = QAction("Begynn på nytt", self, triggered=lambda: self._restart_worklist())
        self._restart.setToolTip("Begynn på arbeidslisten på nytt")
        self._scan_action = QAction("Skann kartet", self, triggered=lambda: self._scan_changed())
        self._scan_action.setCheckable(True)
        self._scan_action.setToolTip("Gå gjennom hele kartet rute for rute, i målestokken det har nå")
        self._restart_scan = QAction("Begynn på nytt", self, triggered=lambda: self._restart_scanning())
        self._restart_scan.setToolTip("Begynn på skanningen på nytt")
        self.addActions([self._forward, self._back, self._approve, self._make_list, self._scan_action])

        self._toggle_panels = QAction("Skjul eller vis alle paneler", self, triggered=lambda: self._panels.toggle_all())
        self._toggle_panels.setAutoRepeat(False)
        self.addAction(self._toggle_panels)
        self._older = QAction("Eldre bilde", self, triggered=lambda: self._compare.step(1))
        self._older.setToolTip("Vis et eldre flybilde ved siden av kartet")
        self._newer = QAction("Nyere bilde", self, triggered=lambda: self._compare.step(-1))
        self._newer.setToolTip("Vis et nyere flybilde ved siden av kartet")
        self.addActions([self._older, self._newer])

        self._check = QAction("Finn feil i topologien", self, triggered=lambda: self._check_topology())
        self._check.setToolTip("Finn glipper, løse ender, doble grenser og andre feil som hindrer flatedanning")
        self._next_fault = QAction("Neste topologifeil", self, triggered=lambda: self._step_fault(True))
        self._previous_fault = QAction("Forrige topologifeil", self, triggered=lambda: self._step_fault(False))
        self._fix_fault = QAction("Rett topologifeil", self, triggered=lambda: self._repair_fault())
        self._fix_fault.setToolTip("Utfør rettingen som vises i kartet, og gå til den neste feilen")
        self._other_fix = QAction("Annen retting", self, triggered=lambda: self._topology.other_choice())
        self._other_fix.setToolTip("Vis den neste av rettingene som er mulige")
        self._topology_actions = (self._check, self._next_fault, self._previous_fault, self._fix_fault, self._other_fix)
        for action in self._topology_actions:
            action.setAutoRepeat(False)
        self.addActions(self._topology_actions)

        self._class_actions = {
            number: QAction(f"Hurtigklasse {number}", self, triggered=partial(self._use_quick_class, number))
            for number in range(1, COUNT + 1)
        }
        self._fetch_class = QAction("Hent klasse", self, triggered=lambda: self._fetch())
        self._fetch_class.setToolTip("Hent klassen fra flaten under pekeren, og gi den til de valgte flatene")
        self._repeat_class = QAction("Gjenta klasse", self, triggered=lambda: self._repeat())
        self._repeat_class.setToolTip("Gi flaten samme klasse som den forrige du endret eller hentet")
        self._edit_classes = QAction("Endre hurtigklasser", self, triggered=lambda: self._edit_quick_classes())
        self._write = QAction("Skriv streng", self, triggered=lambda: self._write_text())
        self._write.setToolTip("Skriv en fritekst på flaten, til kontrollen")
        self._write.setAutoRepeat(False)
        self.addAction(self._write)
        class_actions = [*self._class_actions.values(), self._fetch_class, self._repeat_class]
        for action in class_actions:
            action.setAutoRepeat(False)
        self.addActions(class_actions)

        redo = QKeySequence(QKeySequence.StandardKey.Redo).toString()  # Ctrl+Y på Windows
        self.shortcuts = Shortcuts()
        for key, action, default in (
            ("apne", self._open, "Ctrl+O"),
            ("lagre", self._save, "Ctrl+S"),
            ("lukk_fil", self._close, "Ctrl+W"),
            ("angre", self._undo, "Ctrl+Z"),
            ("gjor_om", self._redo, redo),
            ("del", self._split, "D"),
            ("sla_sammen", self._merge, "S"),
            ("tegn_om", self._redraw, "T"),
            ("ny_flate", self._island, "F"),
            ("ny_grense", self._boundary, "G"),
            ("nytt_punkt", self._new_point, "N"),
            ("slett", self._delete, "Del"),
            ("dann_flater", self._form, ""),
            ("finn_topologifeil", self._check, "O"),
            ("neste_topologifeil", self._next_fault, "J"),
            ("forrige_topologifeil", self._previous_fault, "Shift+J"),
            ("rett_topologifeil", self._fix_fault, "Y"),
            ("annen_retting", self._other_fix, "U"),
            ("bare_grenser", self._plain, "B"),
            ("uten_flater", self._unformed, "Ø"),
            ("signaturer", self._signs, "Å"),
            ("arealtall", self._labels, "A"),
            ("strenger", self._texts, "Shift+K"),
            ("punkter", self._vertices, "P"),
            ("merknader", self._remarks, "M"),
            ("stottelag_info", self._info_action, "I"),
            ("tegnforklaring", self._legend_action, ""),
            ("sammenlign", self._compare_action, "W"),
            ("3d", self._relief_action, "Ctrl+3"),
            ("street_view", self._street_action, "Æ"),
            ("neste_merknad", self._next, "F8"),
            ("forrige_merknad", self._previous, "Shift+F8"),
            ("sok", self._search_action, "Ctrl+F"),
            ("neste_treff", self._next_hit, "F3"),
            ("forrige_treff", self._previous_hit, "Shift+F3"),
            ("velg_treff", self._select_hits, "Ctrl+A"),
            *((f"klasse_{number}", action, str(number)) for number, action in self._class_actions.items()),
            ("hent_klasse", self._fetch_class, "C"),
            ("gjenta_klasse", self._repeat_class, "V"),
            ("streng", self._write, "K"),
            ("lag_arbeidsliste", self._make_list, "Ctrl+Return"),
            ("neste_i_listen", self._forward, "Space"),
            ("forrige_i_listen", self._back, "Shift+Space"),
            ("godkjenn", self._approve, "Z"),
            ("skann", self._scan_action, "R"),
            ("eldre_bilde", self._older, "Q"),
            ("nyere_bilde", self._newer, "E"),
            ("zoom_inn", self._zoom_in, "Ctrl++"),
            ("zoom_ut", self._zoom_out, "Ctrl+-"),
            ("vis_alt", self._zoom, "Ctrl+0"),
            ("velg_kartlag", self._pick_layers, "X"),
            ("skjul_filen", self._hide_file, "H"),
            ("stottelag", self._hide_support, "L"),
            ("paneler", self._toggle_panels, "Ctrl+Tab"),
            ("tema", self._theme_action, ""),
            ("hurtigtaster", self._keys_action, ""),
        ):
            self.shortcuts.add(key, action, default, ALTERNATIVES.get(key, ""))
        self._extensions = ExtensionTools(self.canvas, self._registry, self.shortcuts, self)
        errors = [*map(str, errors), *self._extensions.load(extensions)]
        self._extensions_action.setMenu(self._extensions.menu)
        button = bar.widgetForAction(self._extensions_action)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._extensions.opening.connect(self._release_all)
        self._extensions.changed.connect(self._show)
        self._extensions.message.connect(self.statusBar().showMessage)
        self._extensions.left.connect(self._stop_tool)
        self._extensions.add_requested.connect(self._add_extension)

        self._worklist: Worklist | None = None
        self._lists = SavedLists()
        self._scan: Scan | None = None
        self._scan_scale = 0.0
        """Målestokken for rutene i skanningen."""
        self._warned_progress = False
        self._saved_to: list[Path] = []
        """Filene fremdriften gjelder: den som ble åpnet, og dem den er lagret som."""
        self._chosen: list[int] = []
        """Gruppenumrene til flatene som er valgt."""
        self._chosen_before: list[int] = []
        """Flatene som var valgt da filen ble skjult."""
        self._last_class: Class | None = None
        """Klassen som sist ble satt eller hentet."""
        self._new_class: Class | None = None
        """Klassen de neste nye flatene får, valgt før eller mens de tegnes."""
        self._drawn: int | None = None
        """Gruppenummeret til flaten som nettopp ble tegnet, til verktøyet avsluttes."""
        self._outline = QgsRubberBand(self.canvas, Qgis.GeometryType.Polygon)
        self._outline.setFillColor(QColor(0, 0, 0, 0))
        self._outline.setStrokeColor(QColor(0, 90, 200))
        self._outline.setSecondaryStrokeColor(QColor(255, 255, 255))
        self._outline.setWidth(3)
        self._chosen_marks: list[QgsVertexMarker] = []
        """Ringene rundt punktene som er valgt."""
        self._curve: int | None = None
        """Serienummeret til grensen som er valgt, der flatene ikke er dannet."""
        self._curve_band = QgsRubberBand(self.canvas, Qgis.GeometryType.Line)
        self._curve_band.setStrokeColor(QColor(0, 90, 200))
        self._curve_band.setSecondaryStrokeColor(QColor(255, 255, 255))
        self._curve_band.setWidth(4)
        self._incomplete = False
        """Om noe måtte rettes før resten av flatene kunne dannes."""
        self._surface = SurfacePanel()
        self._surface.editor.chosen.connect(self._change_properties)
        self._surface.text.written.connect(self._change_text)
        self._surface.text.left.connect(self.canvas.setFocus)
        for editor in (self._surface.details, self._surface.optional.details):
            editor.chosen.connect(self._change_detail)
            editor.left.connect(self.canvas.setFocus)
        # Uten denne spør QGIS om hovedpassord og innlogging i terminalen.
        self._credentials = QgsCredentialDialog(self)
        self._background = BackgroundPanel(self.canvas)
        self._background.changed.connect(self._show_background)
        self._background.file_toggled.connect(lambda on: self._file_hidden(not on))
        self._layer_box = LayerBox(self.canvas)
        self._support_box = SupportBox(self.canvas)
        self._support_timer = QTimer(self)
        self._support_timer.setSingleShot(True)
        self._support_timer.setInterval(SUPPORT_WAIT)
        self._support_timer.timeout.connect(self._show_support)
        specifications = [self._registry.load_specification(name) for name in self._registry.specifications]
        self._words = Words(
            {name: codes for spec in specifications for name, codes in spec.codes.items()},
            {name: title for spec in specifications for name, title in spec.titles.items()},
        )
        self._background.message.connect(self.statusBar().showMessage)
        self._compare = ComparePanel(self.canvas, self._background.login, self._background.log_in)
        self._compare.add_button(self._older)
        self._compare.add_button(self._newer)
        self._compare.message.connect(self.statusBar().showMessage)
        self._compare.date_chosen.connect(self._use_photo_date)
        self._compare.hide()
        self._relief = ReliefPanel(self.canvas)
        self._relief.message.connect(self.statusBar().showMessage)
        self._relief.view.pointed.connect(self._point_in_relief)
        self._relief.view.clicked.connect(self._click_in_relief)
        self._relief.hide()
        self._quick = QuickClasses()
        self._quick.add_button(self._edit_classes)
        self._quick.chosen.connect(lambda number: self._use_quick_class(number, pointing=False))
        self._quick.add_keys(KeyLine((self._fetch_class, "Hent"), (self._repeat_class, "Gjenta")))
        self._show_class_keys()
        self._registration = RegistrationPanel()
        self._registration_fold = Fold("Registrering", self._registration)
        properties = PropertiesPanel(self._surface, self._extensions.form, self._registration_fold, self._registration)
        self._extensions.opened.connect(properties.show_form)
        self._extensions.close()
        self._worklist_panel = WorklistPanel()
        for action in (self._back, self._forward, self._restart):
            self._worklist_panel.add_button(action)
        self._worklist_panel.add_button(self._approve, named=True)
        self._worklist_panel.suggested.connect(lambda: self._start_list(self._worklist_panel.suggestion.text()))
        self._scan_panel = ScanPanel()
        self._scan_panel.add_button(self._scan_action)
        self._scan_panel.add_button(self._restart_scan, below=True)
        self._scan_panel.overview.clicked.connect(lambda n, e: self._center_on(QgsPointXY(e, n)))
        self.canvas.extentsChanged.connect(lambda: self._scan_panel.overview.show_view(self.canvas.extent()))
        self._registration.changed.connect(self._registration_changed)
        self._remarks_list = RemarksPanel()
        self._remarks_list.add_button(self._previous)
        self._remarks_list.add_button(self._next)
        self._remarks_list.chosen.connect(self._go_to)
        self._search = SearchPanel(self.canvas)
        for action in (self._previous_hit, self._next_hit, self._select_hits):
            self._search.add_button(action)
        self._search.add_main_button(self._make_list)
        self._search.listed.connect(self._list_hits)
        self._search.chosen.connect(self._go_to_hit)
        self._search.changed.connect(self._show_hits)
        self._search.left.connect(self.canvas.setFocus)
        self._topology = TopologyPanel(self.canvas, *self._topology_actions)
        self._topology.add_button(self._form)
        self._topology.visited.connect(self._visit_fault)
        self._topology.repaired.connect(self._after_loose)
        self._topology.message.connect(self.statusBar().showMessage)
        self._topology.changed.connect(self._show_fault_count)
        lines = [
            KeyLine((self._hide_file, "Skjul filen"), (self._hide_support, "Skjul støttelag")),
            KeyLine((self._pick_layers, "Slå av og på med 1–9")),
        ]
        for place, line in enumerate(lines, 1):
            self._background.layout().insertWidget(place, line)
        panels = self._panels = Panels(self)
        panels.add("arbeidsliste", "Arbeidsliste", self._worklist_panel, LEFT, size=(360, 360))
        panels.add("skanning", "Skanning", self._scan_panel, beside="arbeidsliste")
        panels.add("merknader", "Merknader", self._remarks_list, beside="arbeidsliste")
        panels.add("sok", "Søk", self._search, beside="arbeidsliste")
        panels.add("topologi", "Topologi", self._topology, beside="arbeidsliste")
        panels.add("kartlag", "Kartlag", self._background, LEFT, size=(360, 370))
        panels.add("egenskaper", "Egenskaper", properties, RIGHT, size=(320, 465), scrolls=False)
        panels.add("hurtigklasser", "Hurtigklasser", self._quick, RIGHT, size=(320, 265))
        panels.set_status(self._search, "–")
        self._show_fault_count()
        self._registration_changed()
        self._show_background()
        center = QWidget()
        row = QHBoxLayout(center)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        maps = self._maps = QSplitter(Qt.Orientation.Horizontal)
        maps.setChildrenCollapsible(False)
        beside = self._beside = QSplitter(Qt.Orientation.Vertical)
        beside.setChildrenCollapsible(False)
        beside.addWidget(self._compare)
        beside.addWidget(self._relief)
        beside.hide()
        for part in (beside, self.canvas):
            maps.addWidget(part)
            maps.setStretchFactor(maps.count() - 1, 1)
        row.addWidget(maps, 1)
        self.setCentralWidget(center)
        FieldKey(self._search.field, self._search_action)
        FieldKey(self._surface.text, self._write)
        self._button_keys = show_keys(self, (command.action for command in self.shortcuts.commands.values()))

        self.canvas.xyCoordinates.connect(self._show_surface)
        self.canvas.xyCoordinates.connect(lambda _point: self._support_timer.start())
        self.canvas.installEventFilter(self)
        self._class_label = QLabel()
        self.statusBar().addPermanentWidget(self._class_label)
        self._scale = QLabel()
        self.statusBar().addPermanentWidget(self._scale)
        self.canvas.scaleChanged.connect(self._show_scale)
        self.statusBar().setSizeGripEnabled(False)
        self._backup.failed.connect(self.statusBar().showMessage)
        self._set_theme(theme)
        self._refresh_actions()
        self._panels.start()
        if not self.toolBarBreak(self._view_bar):
            # Et oppsett fra før linjen fantes, legger den ved siden av den andre.
            self.insertToolBarBreak(self._view_bar)
        if errors:
            self._error("Utvidelser som ikke ble lastet", "\n".join(errors))
        self.statusBar().showMessage(START)

    def _add_view_bar(self) -> None:
        """Linjen under verktøyene. Den øverste endrer dataene, og denne endrer bare hva som vises."""
        self.addToolBarBreak()
        bar = self._view_bar = self.addToolBar("Visning")
        bar.setObjectName("visning")
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for number, actions in enumerate(self._views):
            if number:
                bar.addSeparator()
            bar.addActions(actions)
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(space)
        self._panels_menu = QMenu(self)
        self._panels_menu.aboutToShow.connect(self._fill_panels_menu)
        button = self._panels_button = QToolButton()
        button.setText(" Paneler")
        button.setToolTip("Velg hvilke paneler som vises, og hent tilbake standardoppsettet")
        button.setObjectName("panelsbutton")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setMenu(self._panels_menu)
        bar.addWidget(button)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    # Fil

    @_without_cleanup()
    def open(self, path: Path, content: bytes | None = None) -> bool:
        """Åpne filen. ``content`` er innholdet fra en sikkerhetskopi."""
        try:
            session = Session(path, self._registry, content=content)
            session.specification = specification_for(session.document, self._registry)
            layers = DocumentLayers(session.document, session.specification)
            finder = VertexFinder(session.document)
        except (SosiError, OSError) as error:
            self._error("Filen kunne ikke åpnes", str(error))
            return False

        self._close_document()
        self._backup.remove()
        self.session, self._layers, self._finder = session, layers, finder
        self._redrawing.follow(layers.all)
        QgsProject.instance().addMapLayers(layers.all, False)
        self.canvas.setDestinationCrs(reference_system(session.document))
        self._registration.reset(session.specification)
        self._quick.open(session.specification)
        self._saved_to, self._warned_progress = [Path(path)], False
        progress = read_progress(Path(path))
        if progress.get(SCAN):
            self._scan = Scan(session.document)
            self._scan.restore(progress[SCAN])
        self._fill_scan()
        layers.show_plain(self._plain.isChecked())
        self._unformed.setChecked(False)
        layers.show_signs(self._signs.isChecked())
        layers.show_texts(self._texts.isChecked())
        self._labels_changed()
        self._vertices_changed()
        self._remarks_changed()
        self._tool = MoveTool(self.canvas, session, finder, layers, self._describe, lambda: self._in_menu)
        self._tool.moved.connect(self._after_drag)
        self._tool.clicked.connect(self._click)
        self._tool.message.connect(self._tool_message)
        self._tool.rejected.connect(self._surface.show_rejected)
        self._split_tool = SplitTool(self.canvas, session, finder, layers)
        self._split_tool.finished.connect(self._after_split)
        self._split_tool.previewed.connect(self._show_split)
        self._split_tool.message.connect(self.statusBar().showMessage)
        self._split_tool.left.connect(self._stop_tool)
        self._merge_tool = MergeTool(self.canvas, session, layers)
        self._merge_tool.picked.connect(self._pick_for_merge)
        self._merge_tool.merged.connect(self._after_merge)
        self._merge_tool.previewed.connect(self._show_merge)
        self._merge_tool.message.connect(self.statusBar().showMessage)
        self._merge_tool.left.connect(self._stop_tool)
        self._redraw_tool = RedrawTool(self.canvas, session, finder, layers)
        self._redraw_tool.finished.connect(self._after_redraw)
        self._redraw_tool.previewed.connect(self._show_redraw)
        self._redraw_tool.message.connect(self.statusBar().showMessage)
        self._redraw_tool.left.connect(self._stop_tool)
        self._island_tool = IslandTool(self.canvas, session, finder, layers)
        self._island_tool.finished.connect(self._after_island)
        self._island_tool.previewed.connect(self._show_island)
        self._island_tool.message.connect(self.statusBar().showMessage)
        self._island_tool.left.connect(self._stop_tool)
        self._boundary_tool = BoundaryTool(self.canvas, session, finder, layers)
        self._boundary_tool.finished.connect(self._after_loose)
        self._boundary_tool.message.connect(self.statusBar().showMessage)
        self._boundary_tool.left.connect(self._stop_tool)
        self._point_tool = PointTool(self.canvas, session, finder, layers)
        self._point_tool.finished.connect(self._after_point)
        self._point_tool.message.connect(self.statusBar().showMessage)
        self._point_tool.left.connect(self._stop_tool)
        self._extensions.open_document(session, finder, layers)
        self.canvas.setMapTool(self._tool)
        self._show_kind()
        self._search.open(session, layers)
        self._topology.open(session)
        self._open_lists(progress)
        self._fill_remarks()
        self._zoom_to_all()
        self._refresh_actions()

        text = f"{layers.surfaces.featureCount()} flater, {len(session.problems)} feil"
        if count := layers.points.featureCount():
            text += f". {count} punkt uten flate"
        if layers.hidden:
            text += f". {layers.hidden} flater kan ikke vises"
        if session.specification:
            text += f". Merknader fra {session.specification.name}: {len(layers.remarks)}"
        text += ". Klikk på en grense for å velge den, og dra i et punkt på den for å flytte det"
        self._background.open(reference_system(session.document), session.path.name)
        self._compare.open(layers.curves)
        flat = [part.layer for part in (layers.signs, layers.places, layers.texts, layers.place_texts)]
        self._relief.open(layers.curves.crs().authid(), flat)
        if not self.canvas.mapSettings().destinationCrs().isValid():
            text += ". Kartlag krever at filen oppgir EUREF89 UTM"
        self.statusBar().showMessage(text)
        # Uten dette kan Pythons minneopprydding gi rykk når et punkt dras.
        gc.collect()
        gc.freeze()
        return True

    def offer_backups(self) -> bool:
        """Spør om endringer fra en ARDig som ikke ble avsluttet riktig. True når en kopi er åpnet."""
        opened = False
        for backup in abandoned():
            if opened or not (opened := self._offer_backup(backup)):
                backup.release()
        return opened

    def _offer_backup(self, backup: Backup) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Endringer som ikke ble lagret")
        box.setText(f"ARDig ble ikke avsluttet riktig sist. Vil du hente fram endringene i {backup.file.name}?")
        box.setInformativeText(f"Kopien er fra {backup.time:%d.%m.%Y kl. %H:%M}. Filen var {backup.file}.")
        restore = box.addButton("Hent fram", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Slett kopien", QMessageBox.ButtonRole.DestructiveRole)
        later = box.addButton("Spør igjen senere", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(restore)
        box.setEscapeButton(later)
        box.exec()
        try:
            if box.clickedButton() is discard:
                backup.remove()
            if box.clickedButton() is not restore or not self.open(backup.file, backup.document.read_bytes()):
                return False
            # Den gamle kopien fjernes først når den nye er skrevet.
            if self._backup.write():
                backup.remove()
            else:
                backup.release()
        except OSError as error:
            self._error("Sikkerhetskopien kunne ikke brukes", str(error))
            return False
        self.statusBar().showMessage("Endringene er hentet fram. Lagre dem som en ny fil")
        return True

    def save(self) -> bool:
        if not self.session:
            return False
        self._surface.commit()
        old = self.session.path
        suggestion = old.with_name(f"{old.stem}_redigert{old.suffix}")
        name, _ = QFileDialog.getSaveFileName(self, "Lagre som ny fil", str(suggestion), FILTER)
        return bool(name) and self.save_to(Path(name))

    def save_to(self, path: Path) -> bool:
        try:
            self.session.save_as(path)
        except (SosiError, OSError) as error:
            self._error("Filen ble ikke lagret", str(error))
            return False
        self._refresh_actions()
        self.statusBar().showMessage(f"Lagret {path}")
        if path not in self._saved_to:
            self._saved_to.append(path)
        self._save_progress()
        return True

    def _choose_file(self) -> None:
        self._surface.commit()
        if not self._may_discard():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Åpne SOSI-fil", "", FILTER)
        if name:
            self.open(Path(name))

    def close_file(self) -> bool:
        """Lukk filen, og vis vinduet slik det er før en fil åpnes. False betyr at brukeren avbrøt."""
        self._surface.commit()
        if not self.session or not self._may_discard():
            return False
        name = self.session.path.name
        for action, turn in ((self._compare_action, self._compare_changed), (self._relief_action, self._relief_changed)):
            action.setChecked(False)
            turn()
        self._close_document()
        self._saved_to, self._last_class = [], None
        self._registration.reset(None)
        self._quick.open(None)
        self._worklist_panel.clear()
        self._panels.bring_forward(self._worklist_panel)
        self._fill_scan()
        for page, status in ((self._worklist_panel, ""), (self._scan_panel, ""), (self._remarks_list, ""), (self._search, "–")):
            self._panels.set_status(page, status)
        self._legend.fill(set())
        self._show_background()
        self._color_canvas()
        self._refresh_actions()  # Fjerner også sikkerhetskopien.
        self.canvas.refresh()
        self.statusBar().showMessage(f"{name} er lukket. {START}")
        return True

    def _may_discard(self) -> bool:
        """Spør om endringer skal lagres. False betyr at brukeren avbrøt."""
        if not self.session or not self.session.modified:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "Endringer er ikke lagret",
            "Vil du lagre endringene som en ny fil?",
            buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save,
        )
        if answer == buttons.Save:
            return self.save()
        return answer == buttons.Discard

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_toolbars()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._panels.window_shown()

    def createPopupMenu(self) -> QMenu:
        """Menyen Qt viser ved høyreklikk på verktøylinjen."""
        menu = QMenu(self)
        self._panels.fill_menu(menu)
        return menu

    def _fill_panels_menu(self) -> None:
        self._panels_menu.clear()
        self._panels_menu.addAction(self._toggle_panels)
        self._panels_menu.addSeparator()
        self._panels.fill_menu(self._panels_menu)

    def _fit_toolbars(self) -> None:
        """I et smalt vindu får knappene bare ikon, og verktøyene som endrer dataene, beholder teksten lengst."""
        files = (self._open, self._save, self._undo, self._redo)
        tools = (self._split, self._merge, self._redraw, self._island, self._boundary, self._new_point, self._form)
        self._fit(self._bar, (files, tools), FILE_ROOM)
        ways, contents, explanations, pictures = self._views
        self._fit(self._view_bar, (contents, explanations, pictures, ways))

    def _fit(self, bar: QToolBar, groups: tuple[tuple[QAction, ...], ...], room: int = 0) -> None:
        """Ta teksten fra én gruppe om gangen til linjen får plass, med den første gruppen først.

        Bredden på teksten avhenger av skriften på maskinen, så den må måles.
        """
        for narrow in range(len(groups) + 1):
            for number, actions in enumerate(groups):
                styles = Qt.ToolButtonStyle
                style = styles.ToolButtonIconOnly if number < narrow else styles.ToolButtonTextBesideIcon
                for action in actions:
                    button = bar.widgetForAction(action)
                    if button.toolButtonStyle() != style:
                        button.setToolButtonStyle(style)
                        self._button_keys[button].fit()
            bar.layout().invalidate()
            if bar.sizeHint().width() + room <= self.width():
                break

    def closeEvent(self, event) -> None:
        self._surface.commit()
        if self._may_discard():
            self._backup.remove()
            self._panels.save()
            event.accept()
        else:
            event.ignore()

    # Redigering

    def undo(self) -> None:
        self._surface.commit()
        for tool in (self._split_tool, self._redraw_tool, self._island_tool, self._boundary_tool):
            if tool and tool.drawing:
                tool.remove_last()
                return
        if self.session and self.session.can_undo:
            self._change(self.session.undo, "Angret")

    def redo(self) -> None:
        self._surface.commit()
        if self.session and self.session.can_redo:
            self._change(self.session.redo, "Gjort om")

    def _change(self, action, message: str) -> None:
        self._tool.cancel()
        self._split_tool.cancel()
        self._merge_tool.cancel()
        self._redraw_tool.cancel()
        self._island_tool.cancel()
        self._boundary_tool.cancel()
        before = self.session.document
        action()
        self._show(before)
        self.statusBar().showMessage(message)

    def _tool_message(self, text: str) -> None:
        self.statusBar().showMessage(text)
        if not self._tool.dragging:
            self._show_surface(self._pointer)

    def _after_move(self, result) -> None:
        text = self._describe(result)
        self._show(self.session.previous)
        self.statusBar().showMessage(text)

    def _after_drag(self, result) -> None:
        """Velg grensen punktet står på nå, så det kan dras videre. Den nye delen kan ha blitt en egen grense."""
        self._after_move(result)
        place = self._tool.dropped
        found = self._finder.nearest(place.y(), place.x(), REACH * self.canvas.mapUnitsPerPixel())
        if self._curve is None or found is None:
            return
        by_serial = self.session.document.by_serial
        serial, index = found
        if by_serial[serial].coordinates[index] not in by_serial[self._curve].coordinates:
            self._choose_curve(serial)
            self._show_surface(self._pointer)

    def _describe(self, result: ToolRun) -> str:
        """Arealet før og etter for flatene som endres, merknadene og meldingene fra verktøyet."""
        parts, changes = [], []
        for index in sorted(result.affected or ()):
            before = self._layers.areas.get(index)
            if before is not None and (after := surface_area(result.document, result.document.groups[index])) != before:
                group = result.document.groups[index]
                parts.append(f"Flate {group.serial}: fra {area_text(before)} til {area_text(after)}")
                changes.append((group.serial, object_value(group, "ARTYPE") or "", before, after))
        problems = [*result.changed.rules, *result.changed.findings]
        parts += map(str, problems)
        self._surface.show_change(changes, [problem.message for problem in problems])
        return ". ".join([*parts, *result.messages])

    def _registration_changed(self) -> None:
        summary = self._registration.summary
        self._registration_fold.set_summary(summary or "av", bool(summary))
        if self.session:
            self.session.photo_date = self._registration.date
            self.session.registration = self._registration.values
            if self._chosen:
                self._show_texts()

    def _use_photo_date(self, chosen: date) -> None:
        if self._registration.use_date(chosen):
            self.statusBar().showMessage(f"Fotodatoen {chosen:%d.%m.%Y} settes på det du endrer")
        else:
            self.statusBar().showMessage("Spesifikasjonen for filen har ingen regler for fotodato")

    def _compare_changed(self) -> None:
        on = self._compare.turn(self._compare_action.isChecked())
        self._compare_action.setChecked(on)
        self._share_room()

    def _relief_changed(self) -> None:
        on = self._relief.turn(self._relief_action.isChecked())
        self._relief_action.setChecked(on)
        self._share_room()
        if on:
            self._show_chosen_in_relief()

    def _share_room(self) -> None:
        """Bildene ligger over hverandre til venstre, så kartet beholder bredden når det andre slås på."""
        shown = [not panel.isHidden() for panel in (self._compare, self._relief)]
        opened = self._beside.isHidden() and any(shown)
        self._beside.setVisible(any(shown))
        if opened:
            self._maps.setSizes([self._maps.width() // 2] * 2)
        if all(shown):
            self._beside.setSizes([self._beside.height() // 2] * 2)

    def _point_in_relief(self, place: QgsPointXY | None) -> None:
        self._compare.view.point(place)
        if self._layers and not self._drawing:
            self._show_surface(place)

    def _click_in_relief(self, place: QgsPointXY, adding: bool) -> None:
        """Velg det samme som et klikk på stedet i kartet ville gjort. Tegningen foregår bare i kartet."""
        if self.canvas.mapTool() is self._tool and not self._drawing:
            self._click(place, adding)
        else:
            self.statusBar().showMessage("Avslutt verktøyet med Esc før du velger i 3D")

    def _show_chosen_in_relief(self) -> None:
        self._relief.show_chosen([self._outline.asGeometry(), self._curve_band.asGeometry()])

    def _split_changed(self) -> None:
        if not self._split.isChecked():
            self._stop_tool()
            return
        self._release(self._merge, self._redraw, self._island, self._boundary, self._new_point)
        self._drawn = None
        self._split_tool.start()

    def _merge_changed(self) -> None:
        if not self._merge.isChecked():
            self._stop_tool()
            return
        self._release(self._split, self._redraw, self._island, self._boundary, self._new_point)
        self._choose_class(None)
        document, pointed = self.session.document, None
        if self._pointer:
            pointed = self._layers.surface_at(self._pointer)
        kept = self._selected
        if pointed is not None and (kept is None or pointed not in neighbours(document, document.groups[kept])):
            kept = pointed
        self._pick_for_merge(kept)

    def _pick_for_merge(self, index: int | None) -> None:
        """Velg flaten som skal utvides. Er pekeren over en nabo, vises resultatet med en gang."""
        if index != self._selected:
            self._select(index)
        self._merge_tool.begin(index, self._pointer)
        self._show_surface(self._pointer)

    def _redraw_changed(self) -> None:
        if not self._redraw.isChecked():
            self._stop_tool()
            return
        self._release(self._split, self._merge, self._island, self._boundary, self._new_point)
        self._choose_class(None)
        self._redraw_tool.start()

    def _island_changed(self) -> None:
        if not self._island.isChecked():
            self._stop_tool()
            return
        self._release(self._split, self._merge, self._redraw, self._boundary, self._new_point)
        self._drawn = None
        self._island_tool.start()

    def _show_island(self, result: ToolResult | None) -> None:
        """Arealet av den nye flaten, og hva som er igjen av de andre, mens den tegnes."""
        if result is None:
            self._show_surface(self._pointer)
            return
        document, old = result.document, self.session.document
        *_, new, _ = document.groups  # den nye flaten står sist, foran .SLUTT
        changed = [
            (index, group)
            for index, (before, group) in enumerate(zip(old.groups[:-1], document.groups))
            if group is not before and index in self._layers.areas
        ]
        changes = [
            (group.serial, object_value(group, "ARTYPE") or "", self._layers.areas[index], surface_area(document, group))
            for index, group in changed
        ]
        changes = [change for change in changes if change[2] != change[3]]
        extra = [group for group in document.groups[len(old.groups) - 1 : -1] if group.name == "FLATE"]
        area = surface_area(document, new)
        remarks = self._remarks_for(document, [*(group for _, group in changed), *extra])
        self._surface.show_island(area, changes, remarks)
        given = f", og blir {self._quick.name(self._new_class)}" if self._new_class else ""
        self.statusBar().showMessage(f"Den nye flaten er på {area_text(area)}{given}. Høyreklikk eller Enter lager den")

    def _after_island(self, result: ToolRun) -> None:
        self._show(self.session.previous)
        new = max(self._layers.areas)
        text = f"{result.messages[0]} er på {area_text(self._layers.areas[new])}"
        self._finish_new(new, ". ".join([text, *result.messages[2:]]), "Den", result)

    def _finish_new(self, new: int, text: str, which: str, result: ToolRun) -> None:
        """Velg den nye flaten. Verktøyet er fortsatt på, for det er ofte flere som skal tegnes."""
        self._select(new)
        self._drawn = new
        self._show_surface(self._pointer)
        if self._new_class:
            text = f"{text}. {which} ble {self._quick.name(self._new_class)}"
        else:
            text = f"{text}. {which} er valgt, så hurtigklassene gjelder den"
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.statusBar().showMessage(". ".join([text, *findings]))

    # Data uten flater

    def _boundary_changed(self) -> None:
        if not self._boundary.isChecked():
            self._stop_tool()
            return
        self._release(self._split, self._merge, self._redraw, self._island, self._new_point)
        self._choose_class(None)
        self._boundary_tool.start()

    def _new_point_changed(self) -> None:
        if not self._new_point.isChecked():
            self._stop_tool()
            return
        self._release(self._split, self._merge, self._redraw, self._island, self._boundary)
        self._drawn = None
        self._select(None)
        self._point_tool.start()
        # Det neste punktet har ofte samme klasse som det forrige.
        if self._last_class and not self._new_class:
            self._choose_class(self._last_class)

    def _after_loose(self, result: ToolRun) -> None:
        self._show(self.session.previous)
        self.statusBar().showMessage(". ".join(result.messages))

    def _after_point(self, result: ToolRun) -> None:
        self._after_loose(result)
        self._select(len(self.session.document.groups) - 2)  # det nye punktet står rett foran .SLUTT
        self._show_surface(self._pointer)

    def _delete_chosen(self) -> None:
        if not self.session or self._busy():
            return
        document = self.session.document
        serials = [self._curve] if self._curve is not None else [document.groups[i].serial for i in self._chosen]
        if not serials:
            self.statusBar().showMessage("Velg en grense eller et punkt først. Flater slås sammen med «Slå sammen»")
            return
        try:
            result = self.session.run("slett", {"objekt": serials})
        except FAILURES as error:
            self.statusBar().showMessage(f"Ikke slettet. {reason(error)}")
            return
        self._select(None)
        self._after_loose(result)

    def _form_or_dissolve(self) -> None:
        """Dann flater når det er punkt igjen, og ellers gjør flatene om til punkt."""
        if not self.session:
            return
        self._stop_tool()
        forming = self._layers.points.featureCount() > 0
        self.setCursor(Qt.CursorShape.WaitCursor)
        try:
            result = self.session.run("dann-flater" if forming else "fjern-flater", {})
        except FAILURES as error:
            self.statusBar().showMessage(f"{'Ingen flater dannet' if forming else 'Ikke fjernet'}. {reason(error)}")
            return
        finally:
            self.unsetCursor()
        self._incomplete = bool(result.places)
        self._show(self.session.previous)
        messages = result.messages[: len(result.messages) - len(result.places)]
        if result.places:
            self._panels.show_page(self._topology)
            self._topology.find()
            count = len(result.places)
            messages += (f"{count} {'sted' if count == 1 else 'steder'} må rettes, se «Topologi»",)
        self.statusBar().showMessage(". ".join(messages))

    # Topologi

    def _check_topology(self) -> None:
        if self.session:
            self._panels.show_page(self._topology)
            self._topology.find()

    def _step_fault(self, forward: bool) -> None:
        if self.session and self._ready_to_move():
            self._panels.show_page(self._topology)
            self._topology.step(forward)

    def _repair_fault(self) -> None:
        if self.session and self._ready_to_move():
            self._topology.repair()

    def _visit_fault(self, place: QgsPointXY, farthest: float) -> None:
        self._keep_drawing()
        self._select(None)
        self._show_spot(place, farthest)

    def _show_fault_count(self) -> None:
        faults = self._topology.faults
        self._panels.set_status(self._topology, "–" if faults is None else str(len(faults) or "ingen"))

    def _map_point(self, ne: tuple[int, int]) -> QgsPointXY:
        north, east = self._finder.world(ne)
        return QgsPointXY(east, north)

    def _choose_curve(self, serial: int | None) -> None:
        self._curve = serial
        self._curve_band.reset(Qgis.GeometryType.Line)
        if serial is not None:
            for ne in self.session.document.by_serial[serial].coordinates:
                self._curve_band.addPoint(self._map_point(ne))
        self._show_details()
        self._show_chosen_in_relief()

    def _boundary_at(self, point: QgsPointXY) -> int | None:
        """Grensen rett under pekeren, også når den hører til en flate."""
        near = self._layers.curves_near(point, ON_LINE * self.canvas.mapUnitsPerPixel())
        return min(near, key=lambda serial: near[serial].closestSegmentWithContext(point)[0], default=None)

    def _loose_curve_at(self, point: QgsPointXY) -> int | None:
        """Grensen på dette stedet, når den ikke hører til en flate."""
        used = self.session.document.surfaces_by_curve
        near = self._layers.curves_near(point, REACH * self.canvas.mapUnitsPerPixel())
        loose = {serial: curve for serial, curve in near.items() if serial not in used}
        return min(loose, key=lambda serial: loose[serial].closestSegmentWithContext(point)[0], default=None)

    def _object_at(self, point: QgsPointXY) -> int | None:
        """Gruppenummeret til punktet med symbolene på dette stedet, eller til flaten."""
        millimetre = self.canvas.mapUnitsPerPixel() * self.canvas.mapSettings().outputDpi() / 25.4
        found = self._layers.area_point_at(point, millimetre)
        return self._layers.surface_at(point) if found is None else found

    def _show_kind(self) -> None:
        """Vis det som avhenger av om flatene er dannet: tegnforklaringen, bakgrunnen og verktøyene."""
        layers = self._layers
        filled = layers.surfaces.featureCount() and not layers.plain and not layers.unformed
        marks = () if layers.plain else layers.controls.used
        self._legend.fill(layers.area_types if filled else set(), layers.strokes, marks)
        self._color_canvas()

    def _color_canvas(self) -> None:
        """Svarte grenser og strekene fra FYSAK synes ikke på en mørk bakgrunn."""
        gray = self._layers and (self._layers.fysak or self._layers.plain)
        self.canvas.setCanvasColor(QColor(FYSAK_CANVAS if gray else self._theme.canvas))

    def _release(self, *actions: QAction) -> None:
        self._extensions.close()
        for action in actions:
            action.setChecked(False)

    def _release_all(self) -> None:
        self._release(self._split, self._merge, self._redraw, self._island, self._boundary, self._new_point)

    def _add_extension(self) -> None:
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.warning(
            self,
            "Legg til utvidelse",
            "En utvidelse er Python-kode med samme tilgang til maskinen som ARDig. "
            "Den blir kjørt nå, og hver gang ARDig starter. Legg bare til utvidelser du stoler på.",
            buttons.Ok | buttons.Cancel,
            buttons.Cancel,
        )
        if answer != buttons.Ok:
            return
        name, _ = QFileDialog.getOpenFileName(self, "Legg til utvidelse", "", "Python (*.py)")
        if name:
            self.add_extension(Path(name))

    def add_extension(self, file: Path) -> bool:
        try:
            self._extensions.add(file)
        except ExtensionError as error:
            self._error("Utvidelsen ble ikke lagt til", str(error))
            return False
        self.statusBar().showMessage(f"{file.name} er lagt til. Verktøyene ligger under «Utvidelser»")
        return True

    def _show_redraw(self, result: ToolRun | None) -> None:
        """Arealene mens den nye grensen tegnes."""
        if result is None:
            self._show_surface(self._pointer)
            return
        self.statusBar().showMessage(f"Høyreklikk eller Enter tegner om grensen. {self._describe(result)}")

    def _after_redraw(self, result: ToolRun) -> None:
        """Verktøyet er fortsatt på, for det er ofte flere grenser som skal rettes."""
        self._after_move(result)
        self._show_surface(self._pointer)

    def _show_merge(self, document: Document | None) -> None:
        """Flaten slik den blir når naboen under pekeren er med."""
        if document is None:
            self._show_surface(self._pointer)
            return
        surface = document.groups[self._selected]
        kind = object_value(surface, "ARTYPE") or ""
        area = surface_area(document, surface)
        self._surface.show_merge(area, AREA_TYPES.get(kind, (kind,))[0], self._remarks_for(document, [surface]))
        self.statusBar().showMessage(f"Flaten blir {area_text(area)}. Klikk for å slå sammen")

    def _remarks_for(self, document: Document, surfaces: list[Group]) -> list[str]:
        specification = self.session.specification
        if not specification:
            return []
        found = [p.message for surface in surfaces for p in specification.check_group(document, surface)]
        return list(dict.fromkeys(found))

    def _after_merge(self, result: ToolRun) -> None:
        self._show(self.session.previous)
        self._stop_tool()
        text = f"{result.messages[0]}, som nå er {area_text(self._layers.areas[self._selected])}"
        text = ". ".join([text, *result.messages[2:]])
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.statusBar().showMessage(". ".join([text, *findings]))

    def _stop_tool(self) -> None:
        """Gå tilbake til å flytte punkt."""
        self._release_all()
        self._choose_class(None)
        self._drawn = None
        self.canvas.setMapTool(self._tool)
        self._show_surface(self._pointer)
        self.statusBar().clearMessage()

    def _show_split(self, result: ToolResult | None) -> None:
        """Arealet av delene mens linjen tegnes, og hvilke merknader de ville fått."""
        if result is None:
            self._show_surface(self._pointer)
            return
        document = result.document
        parts = self._parts(document, self._split_tool.surface)
        areas = [surface_area(document, part) for part in parts]
        self._surface.show_split(areas, self._remarks_for(document, parts))
        given = f", og den minste blir {self._quick.name(self._new_class)}" if self._new_class else ""
        self.statusBar().showMessage(f"Delene blir {_and(map(area_text, areas))}{given}. Høyreklikk eller Enter deler flaten")

    def _parts(self, document: Document, index: int) -> list[Group]:
        """Flaten med dette gruppenummeret og de nye flatene, slik de blir."""
        first = len(self.session.document.groups) - 1
        new = [group for group in document.groups[first:] if group.name == "FLATE"]
        return [document.groups[index], *new]

    def _after_split(self, result: ToolRun) -> None:
        before = self.session.previous
        self._show(before)
        new = [i for i in range(len(before.groups) - 1, len(result.document.groups)) if i in self._layers.areas]
        divided = self._split_tool.surface
        parts = [divided, *new]
        text = f"Flate {result.document.groups[divided].serial} er delt i "
        text += _and(area_text(self._layers.areas[i]) for i in parts)
        # Den minste delen er oftest den som skal få nye egenskaper.
        self._finish_new(new[-1], text, "Den minste", result)

    @property
    def _selected(self) -> int | None:
        """Gruppenummeret til den valgte flaten. None når ingen eller flere er valgt."""
        return self._chosen[0] if len(self._chosen) == 1 else None

    def _click(self, point: QgsPointXY | None, adding: bool) -> None:
        if point is None and self._pick_layers.isChecked():  # Esc
            self._pick_layers.setChecked(False)
            self._layer_keys_changed()
            return
        if self._file_is_hidden:
            return
        index = self._object_at(point) if point else None
        if not adding:
            curve = None
            if point and (index is None or index in self._layers.areas):
                curve = self._boundary_at(point)
                if curve is None and index is None:
                    curve = self._loose_curve_at(point)
            self._select(index if curve is None else None)
            if curve is not None:
                self._choose_curve(curve)
                self.statusBar().showMessage(f"Grense {curve} er valgt. Dra i et punkt på den for å flytte det")
        elif index in self._chosen:
            self._choose([other for other in self._chosen if other != index])
        elif index is not None:
            self._choose([*self._chosen, index])
        self._show_surface(self._pointer)

    def _select(self, index: int | None) -> None:
        """Velg flaten som skal kunne endres. None fjerner valget."""
        self._choose([] if index is None else [index])

    def _choose(self, indexes: list[int]) -> None:
        """Velg flatene som skal kunne endres samlet."""
        if indexes != self._chosen or self._curve is not None:
            self._surface.commit()
        self._chosen = indexes
        self._remarks_list.follow(indexes[-1] if indexes else None)
        self._outline.reset(Qgis.GeometryType.Polygon)
        self._choose_curve(None)
        for mark in self._chosen_marks:
            self.canvas.scene().removeItem(mark)
        self._chosen_marks = []
        for index in indexes:
            if index in self._layers.areas:
                self._outline.addGeometry(self._layers.outline(index), self._layers.surfaces)
            elif is_area_point(self.session.document.groups[index]):
                self._chosen_marks.append(self._mark_point(self._layers.outline(index).asPoint()))
        found = [self._editable(index) for index in indexes]
        rule = found[0][0] if found else None
        if any(other is not rule for other, _ in found):
            rule = None
        if rule:
            self._surface.editor.edit(rule, self.session.specification.codes, [values for _, values in found])
        elif indexes:
            which = "flaten" if len(indexes) == 1 else "disse flatene samlet"
            self.statusBar().showMessage(f"Egenskapene til {which} kan ikke endres her")
        if self._selected is None and self._merge.isChecked():
            self._stop_tool()
        self._editing = rule is not None
        self._show_details()
        self._show_chosen_in_relief()

    @property
    def _in_menu(self) -> list[Group]:
        """Objektene egenskapene i menyen gjelder: flatene og punktene som er valgt, eller grensen."""
        if not self.session:
            return []
        document = self.session.document
        if self._curve is not None:
            return [document.by_serial[self._curve]]
        return [document.groups[index] for index in self._chosen]

    def _show_details(self) -> None:
        """Vis resten av egenskapene til det som er valgt, og gi dem plass. De valgfrie står nederst."""
        groups = self._in_menu
        specification = self.session.specification if self.session else None
        key = tuple(group.serial for group in groups)
        for editor, properties in (
            (self._surface.details, required_properties),
            (self._surface.optional.details, optional_properties),
        ):
            kinds = {properties(specification, group) for group in groups}
            names = kinds.pop() if len(kinds) == 1 else ()
            values = [[_detail(group, name) for name in names] for group in groups] if names else []
            editor.edit(specification, names, key, values)
        self._show_texts()
        self._surface.set_editing(self._editing, self._curve is not None)

    def _change_detail(self, name: str, text: str) -> None:
        """Gi det som er valgt en ny verdi for én av egenskapene under klassen."""
        groups, before = self._in_menu, self.session.document
        specification = self.session.specification
        try:
            value = parsed(specification, name, text)
            self.session.run("påkrevd", {"objekt": [group.serial for group in groups], "sett": [f"{name}={value}"]})
        except FAILURES as error:
            self._show_details()
            self.statusBar().showMessage(f"Ikke endret. {reason(error)}")
            return
        if self.session.document is before:
            self._show_details()
            return
        self._show(before)
        kind = "Grense" if self._curve is not None else "Flate" if groups[0].name == "FLATE" else "Punkt"
        which = f"{kind} {groups[0].serial}" if len(groups) == 1 else f"{len(groups)} {'flater' if kind == 'Flate' else 'punkt'}"
        said = specification.codes.get(leaf(name), {}).get(value, text.strip())
        self.statusBar().showMessage(f"{which} er endret: {leaf(name).capitalize()} {said or 'er fjernet'}")

    def _mark_point(self, place: QgsPointXY) -> QgsVertexMarker:
        mark = QgsVertexMarker(self.canvas)
        mark.setIconType(QgsVertexMarker.IconType.ICON_CIRCLE)
        mark.setIconSize(26)
        mark.setPenWidth(3)
        mark.setColor(QColor(0, 90, 200))
        mark.setCenter(place)
        return mark

    def _editable(self, index: int) -> tuple[AllowedCombinations | None, list[str | None]]:
        """Regelen for lovlige valg og verdiene nå, None der en mangler. Uten regel når en står flere ganger."""
        group, specification = self.session.document.groups[index], self.session.specification
        rule = specification.combinations_for(group) if specification else None
        values = [object_value(group, name) for name in rule.properties] if rule else []
        several = any(len(group.values(name)) > 1 for name in rule.properties) if rule else False
        return (None, []) if several else (rule, values)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.canvas and event.type() == QEvent.Type.Leave:
            self._pointer = None  # Ellers virker tastene på flaten pekeren var over sist.
            self._show_support()
        elif watched is self.canvas and event.type() == QEvent.Type.Resize:
            self._support_box.place()
            self._layer_box.place()
        return False

    def _use_quick_class(self, number: int, _checked: bool = False, pointing: bool = True) -> None:
        if values := self._quick.classes.get(number):
            self._set_class(values, pointing)
        elif self.session:
            self.statusBar().showMessage(f"Hurtigklasse {number} er tom")

    def _repeat(self) -> None:
        if self._last_class:
            self._set_class(self._last_class)
        elif self.session:
            self.statusBar().showMessage("Ingen klasse å gjenta ennå. Endre en flate, eller hent klassen fra en")

    def _fetch(self) -> None:
        """Hent klassen fra flaten under pekeren. Er andre flater valgt, får de den med en gang."""
        if not self.session or self._busy():
            return
        index = self._object_at(self._pointer) if self._pointer else None
        values = self._class_of(index) if index is not None else None
        if not values:
            self.statusBar().showMessage("Pek på en flate i kartet for å hente klassen")
            return
        self._last_class = values
        if self._choosing_class or any(other != index for other in self._chosen):
            self._set_class(values)
        else:
            self.statusBar().showMessage(f"Hentet {self._quick.name(values)}")

    def _set_class(self, values: Class, pointing: bool = True) -> None:
        """Gi de valgte flatene hele klassen. Er ingen valgt, gjelder det flaten under pekeren."""
        rule = self._quick.rule
        if self._busy():
            return
        if not rule or values not in rule.allowed:
            self.statusBar().showMessage("Klassen kan ikke brukes i denne filen")
            return
        if self._choosing_class:
            self._choose_class(None if values == self._new_class else values)
            return
        indexes = self._chosen
        if not indexes and pointing and self._pointer:
            found = self._object_at(self._pointer)
            indexes = [] if found is None else [found]
        if not indexes:
            self.statusBar().showMessage("Velg en flate først, eller pek på den og bruk hurtigtasten")
            return
        found = [self._editable(index) for index in indexes]
        if any(other is not rule for other, _ in found):
            self.statusBar().showMessage("Egenskapene til flaten kan ikke endres her")
            return
        self._last_class = values
        new = [{n: v for n, v, o in zip(rule.properties, values, before) if v != o} for _, before in found]
        if any(new):
            self._change_properties(new, indexes)
        else:
            self.statusBar().showMessage(f"Er alt {self._quick.name(values)}")

    @property
    def _surface_tool(self) -> SurfaceTool | None:
        """Verktøyet som lager nye flater, når det er i bruk."""
        tool = self.canvas.mapTool()
        return tool if isinstance(tool, SurfaceTool) else None

    @property
    def _choosing_class(self) -> bool:
        """Om en klasse gjelder de neste nye flatene, og ikke den som nettopp ble tegnet."""
        tool = self._surface_tool
        just_drawn = self._drawn is not None and self._drawn == self._selected
        return tool is not None and (tool.drawing or self._new_class is not None or not just_drawn)

    def _choose_class(self, values: Class | None) -> None:
        """Gi de neste nye flatene denne klassen, til brukeren velger en annen eller avslutter verktøyet."""
        if values == self._new_class:
            return
        self._new_class = values
        name = self._quick.name(values) if values else ""
        self._class_label.setText(f"Nye flater blir: {name}" if values else "")
        for tool in (self._split_tool, self._island_tool, self._point_tool):
            if tool:
                tool.new_class = dict(zip(self._quick.rule.properties, values)) if values else None
                tool.refresh()
        self._last_class = values or self._last_class
        if not any(tool and tool.drawing for tool in (self._split_tool, self._island_tool)):
            self.statusBar().showMessage(
                f"{'Nye punkt' if self._new_point.isChecked() else 'Nye flater'} blir {name}. Samme tast en gang til slår det av"
                if values
                else "Velg klassen til punktet, med 1 til 9, C eller V"
                if self._new_point.isChecked()
                else "Nye flater får samme klasse som flaten de kommer fra"
            )

    def _busy(self) -> bool:
        """Om et verktøy er i bruk, så flatene ikke bør endres nå."""
        tool = self.canvas.mapTool()
        ready = tool is self._tool and not (self._tool and self._tool.dragging)
        ready |= tool is self._redraw_tool and not (tool and tool.drawing)
        ready |= self._surface_tool is not None
        if not ready:
            self.statusBar().showMessage("Avslutt verktøyet med Esc før du endrer flaten")
        return not ready

    def _class_of(self, index: int) -> Class | None:
        rule, values = self._editable(index)
        return tuple(values) if rule and rule is self._quick.rule and None not in values else None

    def _edit_quick_classes(self) -> None:
        self._quick.edit(self._class_of(self._selected) if self._selected is not None else None, self).exec()

    def _show_class_keys(self) -> None:
        form = QKeySequence.SequenceFormat.NativeText
        self._quick.show_keys({number: a.shortcut().toString(form) for number, a in self._class_actions.items()})

    def _change_properties(self, values: list[dict[str, str]], indexes: list[int] | None = None) -> None:
        """Gi hver flate sine nye verdier, i ett steg som kan angres. Uten ``indexes`` gjelder det de valgte."""
        indexes = self._chosen if indexes is None else indexes
        together: dict[tuple[tuple[str, str], ...], list[int]] = {}
        for index, new in zip(indexes, values):
            if new:
                together.setdefault(tuple(new.items()), []).append(self.session.document.groups[index].serial)
        steps = [
            {"objekt": serials, "sett": [f"{name}={value}" for name, value in new]}
            for new, serials in together.items()
        ]
        try:
            result = self.session.run("endre", *steps)
        except FAILURES as error:
            self._choose(self._chosen)
            self.statusBar().showMessage(f"Ikke endret. {error}")
            return
        self._show(self.session.previous)
        # Lister som er endret på flere flater kan ha gitt dem ulike klasser, og da er ingen den siste.
        classes = {self._class_of(index) for index, new in zip(indexes, values) if new}
        self._last_class = classes.pop() if len(classes) == 1 else self._last_class
        codes = self.session.specification.codes
        first, *others = together
        common = [(name, value) for name, value in first if all((name, value) in other for other in others)]
        names = ", ".join(codes.get(name, {}).get(value, value) for name, value in common)
        serials = [serial for step in steps for serial in step["objekt"]]
        points = not any(index in self._layers.areas for index in indexes)
        one, many = ("Punkt", "punkt") if points else ("Flate", "flater")
        which = f"{one} {serials[0]} er endret" if len(serials) == 1 else f"{len(serials)} {many} er endret"
        new = [str(problem) for problem in (*result.new.rules, *result.new.findings)]
        if len(new) > 3:
            new = [*new[:2], f"{len(new) - 2} merknader til"]
        self.statusBar().showMessage(". ".join([f"{which}: {names}" if names else which, *new]))

    @property
    def _free_text(self) -> FreeText | None:
        specification = self.session.specification if self.session else None
        return specification.free_text if specification else None

    def _title_of(self, name: str) -> str:
        return self.session.specification.titles.get(name, name.capitalize())

    def _text_of(self, index: int) -> str:
        try:
            return free_text(self.session.document.groups[index], self._free_text.property)
        except SosiError:
            return ""  # Står flere ganger. Da sier verktøyet fra når den skal endres.

    def _show_texts(self) -> None:
        """Vis friteksten til flatene som er valgt."""
        definition = self._free_text if self._editing and self._curve is None else None
        self._surface.optional.show_text(self._title_of(definition.property) if definition else "")
        if definition:
            initials = self._registration.initials.text()
            hint = f"{initials} fritekst" if initials else "Fritekst"
            self._surface.text.show_texts(tuple(self._chosen), [self._text_of(i) for i in self._chosen], hint)

    def _write_text(self) -> None:
        """Gå til feltet for fritekst. Er ingen flate valgt, gjelder det den under pekeren."""
        if not self.session or self._busy():
            return
        if not self._free_text:
            self.statusBar().showMessage("Spesifikasjonen for filen har ingen fritekst")
            return
        if not self._chosen:
            index = self._object_at(self._pointer) if self._pointer else None
            if index is None:
                self.statusBar().showMessage("Velg en flate først, eller pek på den og bruk hurtigtasten")
                return
            self._select(index)
            self._show_surface(self._pointer)
        if self._editing:
            self._surface.text.setFocus()
            self._surface.text.end(False)

    def _change_text(self, text: str) -> None:
        """Skriv friteksten på flatene som er valgt, med initialene foran."""
        field = self._surface.text
        text = with_initials(text, self._registration.initials.text(), field.old)
        serials = [self.session.document.groups[index].serial for index in self._chosen]
        before = self.session.document
        try:
            self.session.run("streng", {"objekt": serials, "tekst": text})
        except FAILURES as error:
            self._show_texts()
            self.statusBar().showMessage(f"Ikke endret. {error}")
            return
        if self.session.document is before:
            self._show_texts()
            return
        self._show(before)
        name = self._title_of(self._free_text.property)
        which = f"flate {serials[0]}" if len(serials) == 1 else f"{len(serials)} flater"
        if not all(index in self._layers.areas for index in self._chosen):
            which = which.replace("flate ", "punkt ").replace("flater", "punkt")
        self.statusBar().showMessage(f"{name} på {which}: {text}" if text else f"{name} på {which} er fjernet")

    def _show(self, before: Document) -> None:
        document = self.session.document
        changed = affected_groups(before, document)
        if changed is None:
            # Et verktøy fra en utvidelse har byttet om objekter, så alt må tegnes på nytt. En gruppe
            # som har gått fra grense til flate fjernes i første runde og legges til i den andre.
            changed = set(range(max(len(before.groups), len(document.groups))))
            self._select(None)
            self._layers.update(document, changed)
        self._layers.update(document, changed)
        self._finder.update(document, changed)
        self._show_kind()
        self._fill_remarks()
        self._search.update_document(changed)
        self._topology.update_document()
        if self._worklist is not None:
            self._worklist.update()
            self._fill_worklist()
        if changed.intersection(self._chosen):
            groups = document.groups
            self._choose(
                [i for i in self._chosen if i < len(groups) and (groups[i].name == "FLATE" or is_area_point(groups[i]))]
            )
        if self._curve is not None:
            curve = document.by_serial.get(self._curve)
            self._choose_curve(self._curve if curve and curve.name in CURVES else None)
        self._show_surface(self._pointer)
        self._refresh_actions()

    # Arbeidsliste og skanning

    def _open_lists(self, progress: dict) -> None:
        """Hent arbeidslisten brukeren holdt på med. Uten en er panelet tomt til brukeren lager den."""
        definition = self.session.specification.worklist if self.session.specification else None
        name = definition.name if definition else ""
        self._lists = SavedLists(progress.get(WORKLISTS), progress.get(OLD_WORKLIST), name)
        self._worklist_panel.clear(name)
        self._panels.set_status(self._worklist_panel, "ingen")
        self._panels.bring_forward(self._worklist_panel)
        if search := self._lists.search:
            try:
                self._set_list(search)
            except QueryError as error:
                self.statusBar().showMessage(f"Arbeidslisten «{search}» kan ikke brukes. {error}")

    def _set_list(self, search: str) -> None:
        """Bytt til treffene i dette søket. Framdriften i den forrige listen huskes."""
        if self._worklist is not None:
            self._lists.keep(self._worklist)
        finder = self._search.finder
        worklist = Worklist(finder, finder.parse(search), search)
        self._lists.open(worklist)
        self._worklist = worklist
        self._fill_worklist()

    def _list_hits(self) -> None:
        if not self.session:
            return
        if text := self._search.take_text():
            self._start_list(text)
        else:
            self.statusBar().showMessage("Ingen treff å lage arbeidsliste av. Skriv hva du vil finne i søkefeltet")

    def _start_list(self, search: str) -> None:
        """Lag listen, og gå til den første, eller dit brukeren var sist."""
        self._stop_scanning()
        if not self._ready_to_move():
            return
        self._set_list(search)
        self._refresh_actions()
        self.canvas.setFocus()
        self._visit(self._worklist.next())

    def _step_forward(self) -> None:
        if not self._can_visit():
            return
        if self._scanning:
            # Er kartet flyttet litt, er det også sett. Er det zoomet ut, vises det for smått til det.
            close = self.canvas.scale() <= self._scan_scale * 1.01
            self._scan.approve(*([self._tile_in_view()] if close else []))
            self._show_tile(self._next_tile())
            self._save_progress()
            return
        if self._worklist.current is None and (chosen := self._chosen_in_list()):
            self._worklist.visit(chosen[-1])
        self._visit(self._worklist.next())

    def _step_back(self) -> None:
        if not self._can_visit():
            return
        if self._scanning:
            if tile := self._scan.back():
                self._show_tile(tile)
                self._save_progress()
            else:
                self.statusBar().showMessage("Dette er den første ruten")
            return
        self._visit(self._worklist.previous())

    def _chosen_in_list(self) -> list[int]:
        """Serienumrene til det som er valgt i kartet og er med i arbeidslisten."""
        serials = [self.session.document.groups[index].serial for index in self._chosen]
        return [serial for serial in serials if serial in self._worklist]

    def _approve_chosen(self) -> None:
        """Godkjenn det som er valgt, eller det listen står på når ingenting er valgt. Kartet blir stående."""
        self._approve.setChecked(False)  # Knappen viser om objektet er godkjent, og settes av _fill_worklist.
        if not self.session:
            return
        if self._worklist is None:
            self.statusBar().showMessage(NO_LIST)
            return
        serials = self._chosen_in_list()
        if not serials and not self._chosen and self._worklist.current in self._worklist:
            serials = [self._worklist.current]
        if not serials:
            self._fill_worklist()
            self.statusBar().showMessage("Det som er valgt, er ikke med i arbeidslisten")
            return
        approved = self._worklist.toggle(*serials)
        self._fill_worklist()
        which = self._object_name(serials[0]) if len(serials) == 1 else f"{len(serials)} objekter"
        self.statusBar().showMessage(f"{which} er godkjent" if approved else f"{which} er ikke godkjent lenger")
        self._save_progress()

    def _object_name(self, serial: int) -> str:
        return f"{OBJECTS.get(self._worklist[serial].kind, 'Punkt')} {serial}"

    def _restart_worklist(self) -> None:
        if self._worklist is None:
            return
        count = len(self._worklist.approved)
        if not count or self._confirm(f"Vil du fjerne godkjenningen av {count} objekter, og begynne på arbeidslisten på nytt?"):
            self._worklist.restart()
            self._fill_worklist()
            self._save_progress()

    def _fill_worklist(self) -> None:
        worklist = self._worklist
        self._worklist_panel.fill(worklist)
        here = f"{worklist.position} av " if worklist.position else ""
        self._panels.set_status(self._worklist_panel, f"{here}{len(worklist)}")
        self._approve.setChecked(worklist.current in worklist.approved)

    def _fill_scan(self) -> None:
        self._scan_panel.fill(self._scan)
        done = self._scan is not None and self._scan.seen >= self._scan.cells
        share = f"{int(self._scan.share * 100)} % sett" if self._scan else "ikke startet"
        self._panels.set_status(self._scan_panel, "ferdig" if done else share)

    @property
    def _drawing(self) -> bool:
        tools = (self._split_tool, self._redraw_tool, self._island_tool, self._boundary_tool)
        return self._tool.dragging or any(tool.drawing for tool in tools)

    def _can_visit(self) -> bool:
        if not self.session:
            return False
        if self._worklist is None and not self._scanning:
            self.statusBar().showMessage(NO_LIST)
            return False
        return self._ready_to_move()

    def _ready_to_move(self) -> bool:
        if self._drawing:
            self.statusBar().showMessage("Gjør ferdig det du tegner først, eller avbryt med Esc")
            return False
        return True

    def _visit(self, serial: int | None) -> None:
        self._fill_worklist()
        self._panels.show_page(self._worklist_panel)
        if serial is None:
            empty = "er tom" if not len(self._worklist) else "er gjennomgått, og alle er godkjent"
            self.statusBar().showMessage(f"Arbeidslisten {empty}")
            return
        record = self._worklist[serial]
        self._show_object(record)
        if record.kind == "grenser":
            self._choose_curve(serial)
            self._show_surface(self._pointer)
        self.statusBar().showMessage(f"{self._object_name(serial)}. {self._worklist_panel.status.text()}")
        self._save_progress()

    def _show_object(self, record: Record) -> None:
        """Vis objektet i den målestokken brukeren har, hvis det får plass. En flate blir også valgt."""
        self._keep_drawing()
        point = is_area_point(record.group)
        self._select(record.index if record.kind == "flater" or point else None)
        if point:
            self._show_spot(self._layers.outline(record.index).asPoint())
        elif geometry := self._search.geometry(record):
            extent = geometry.boundingBox()
            extent.grow(1)  # Et punkt og en rett linje har ingen flate å zoome til.
            self._show_extent(extent)
        self._show_surface(self._pointer)

    def _keep_drawing(self) -> None:
        """La verktøyet stå på når kartet går videre, så brukeren kan tegne på det neste stedet med en gang."""
        tool = self.canvas.mapTool()
        if not isinstance(tool, LineTool) or tool.drawing:
            self._stop_tool()

    def _show_extent(self, extent: QgsRectangle) -> None:
        extent.scale(FIT)
        view = self.canvas.extent()
        filled = max(extent.width() / view.width(), extent.height() / view.height())
        if SMALLEST <= filled <= 1 or (filled < SMALLEST and self.canvas.scale() <= CLOSEST * 1.01):
            self.canvas.setCenter(extent.center())
        else:
            self.canvas.setExtent(extent)
            if self.canvas.scale() < CLOSEST:
                self.canvas.zoomScale(CLOSEST)
        self.canvas.refresh()

    def _show_spot(self, place: QgsPointXY, farthest: float = FAR) -> None:
        """Vis et sted som ikke har noen utstrekning, i den målestokken brukeren har når den er nær nok."""
        self.canvas.setCenter(place)
        if self.canvas.scale() > farthest * 1.01:
            self.canvas.zoomScale(farthest)
        self.canvas.refresh()

    def _save_progress(self) -> None:
        if self._worklist is not None:
            self._lists.keep(self._worklist)
        parts = {WORKLISTS: self._lists, SCAN: self._scan}
        data = {name: state for name, part in parts.items() if part and (state := part.state())}
        if not data:
            return
        try:
            if not write_progress(self._saved_to, data) and not self._warned_progress:
                self._warned_progress = True
                self.statusBar().showMessage(
                    "ARDig kan ikke skrive ved siden av SOSI-filen, så fremdriften huskes bare på denne maskinen"
                )
        except OSError as error:
            self.statusBar().showMessage(f"Fremdriften ble ikke lagret: {error}")

    @property
    def _scanning(self) -> bool:
        return self._scan_action.isChecked()

    def _scan_changed(self) -> None:
        """Start, bytt målestokk, eller avslutt når kartet er i målestokken det skannes i."""
        changed = abs(self.canvas.scale() / self._scan_scale - 1) > 0.01 if self._scan_scale else True
        if not self._scanning and not changed:
            self._stop_scanning()
            self.statusBar().showMessage("Skanningen er avsluttet. ARDig husker hva du har sett")
            return
        self._scan_action.setChecked(True)
        if not self._can_visit():
            self._scan_action.setChecked(self._scan_scale > 0)
            return
        self._scan = self._scan or Scan(self.session.document)
        self._scan_scale = self.canvas.scale()
        self._show_tile(self._next_tile())

    def _stop_scanning(self) -> None:
        self._scan_action.setChecked(False)
        self._scan_scale = 0.0

    def _next_tile(self) -> Tile | None:
        # Er kartet zoomet for å se nærmere på noe, har rutene likevel målestokken fra starten.
        self.canvas.zoomScale(self._scan_scale)
        view = self._tile_in_view()
        return self._scan.move(view.height, view.width)

    def _tile_in_view(self) -> Tile:
        view = self.canvas.extent()
        return Tile(view.center().y(), view.center().x(), view.height(), view.width())

    def _show_tile(self, tile: Tile | None) -> None:
        self._fill_scan()
        self._panels.show_page(self._scan_panel)
        if tile is None:
            self._stop_scanning()
            self.statusBar().showMessage("Hele kartet er sett")
            return
        self._keep_drawing()
        # Ellers ville hurtigklassene gjelde en flate som ikke vises lenger.
        self._select(None)
        self.canvas.zoomScale(self._scan_scale)
        self._center_on(QgsPointXY(tile.east, tile.north))
        scale = f"{self._scan_scale:,.0f}".replace(",", " ")
        self.statusBar().showMessage(f"Skanner i 1:{scale}. {self._scan_panel.status.text()}")

    def _center_on(self, place: QgsPointXY) -> None:
        self.canvas.setCenter(place)
        self.canvas.refresh()

    def _restart_scanning(self) -> None:
        if not self._scan or not self._confirm("Vil du fjerne det du har sett, og begynne på skanningen på nytt?"):
            return
        self._scan.restart()
        self._stop_scanning()
        self._fill_scan()
        self._save_progress()

    def _confirm(self, question: str) -> bool:
        buttons = QMessageBox.StandardButton
        chosen = buttons.Yes | buttons.Cancel
        return QMessageBox.question(self, "Begynn på nytt", question, chosen, buttons.Cancel) == buttons.Yes

    # Merknader

    def _fill_remarks(self) -> None:
        document = self.session.document
        self._remarks_list.fill(document, document.known_problems, self._layers.remarks)
        self._panels.set_status(self._remarks_list, str(self._remarks_list.count or "ingen"))

    def _step_remark(self, forward: bool) -> None:
        self._panels.show_page(self._remarks_list)
        if self.session and self._remarks_list.step(forward) is None:
            self.statusBar().showMessage("Ingen flater har merknader")

    def _go_to(self, index: int) -> None:
        """Velg flaten, og vis den med litt av det som ligger rundt."""
        self._keep_drawing()
        self._select(index)
        if index not in self._layers.areas and is_area_point(self.session.document.groups[index]):
            self._show_spot(self._layers.outline(index).asPoint())
            self._show_surface(self._pointer)
            return
        extent = self._layers.outline(index).boundingBox()
        if not extent.isNull():
            extent.scale(2)
            self.canvas.setExtent(extent)
            if self.canvas.scale() < CLOSEST:
                self.canvas.zoomScale(CLOSEST)
            self.canvas.refresh()
        self._show_surface(self._pointer)

    # Søk

    def _start_search(self) -> None:
        if self.session:
            self._panels.show_page(self._search)
            self._search.start()

    def _step_hit(self, forward: bool) -> None:
        if not self.session:
            return
        self._panels.show_page(self._search)
        if self._search.step(forward) is None:
            self.statusBar().showMessage("Ingen treff å gå til. Skriv hva du vil finne i søkefeltet")

    def _go_to_hit(self, record: Record) -> None:
        self._show_object(record)
        hits = self._search.hits
        self.statusBar().showMessage(f"Treff {hits.row + 1} av {len(hits)}")

    def _select_all_hits(self) -> None:
        if not self.session:
            return
        groups = self.session.document.groups
        indexes = [
            record.index
            for record in self._search.hits.records
            if record.kind == "flater" or is_area_point(groups[record.index])
        ]
        if not indexes:
            self.statusBar().showMessage("Ingen flater i treffene å velge")
            return
        self._keep_drawing()
        self._choose(indexes)
        self._show_surface(self._pointer)
        self.canvas.setFocus()
        self.statusBar().showMessage(f"{len(indexes)} flater er valgt. Hurtigklassene og listene i panelet gjelder alle")

    def _show_hits(self) -> None:
        count = len(self._search.hits)
        self._panels.set_status(self._search, str(count) if self._search.searching else "–")
        self._show_background()

    # Visning

    def _refresh_actions(self) -> None:
        session = self.session
        self._save.setEnabled(session is not None)
        self._close.setEnabled(session is not None)
        self._redraw.setEnabled(session is not None)
        surfaces = session is not None and self._layers.surfaces.featureCount() > 0
        points = session is not None and self._layers.points.featureCount() > 0
        loose = session is not None and (points or not surfaces or self._incomplete)
        self._island.setEnabled(surfaces)
        if session is not None and not surfaces and self._unformed.isChecked():
            self._unformed.setChecked(False)  # Nå er dataene slik. Dannes flatene, skal de vises.
            self._unformed_changed()
        self._texts.setEnabled(not self._plain.isChecked())
        for action in (self._unformed, self._signs):
            action.setEnabled((surfaces or session is None) and not self._plain.isChecked())
        for action in (self._boundary, self._new_point):
            action.setEnabled(loose)
            action.setVisible(loose)
        for action in (self._split, self._merge, self._island):
            action.setVisible(surfaces or not loose)
        self._delete.setEnabled(loose)
        self._form.setEnabled(points or surfaces)
        self._form.setText("Dann flater" if loose else "Fjern flater")
        self._form.setIconText(f" {self._form.text()}")
        self._form.setToolTip(
            "Dann en flate rundt hvert punkt" if loose else "Gjør flatene om til punkt med de samme egenskapene"
        )
        self._zoom.setEnabled(session is not None)
        self._undo.setEnabled(session is not None and session.can_undo)
        self._redo.setEnabled(session is not None and session.can_redo)
        for action in (self._split, self._merge):
            action.setEnabled(surfaces)
        self._restart.setEnabled(self._worklist is not None)
        for action in (self._forward, self._back, self._approve, self._make_list, self._scan_action, self._restart_scan):
            action.setEnabled(session is not None)
        for action in (self._search_action, self._next_hit, self._previous_hit, self._select_hits):
            action.setEnabled(session is not None)
        for action in (self._zoom_in, self._zoom_out, self._next, self._previous):
            action.setEnabled(session is not None)
        self._hide_file.setEnabled(session is not None)
        self._street_action.setEnabled(session is not None)
        # Ingen skal endre eller godkjenne noe de ikke ser.
        hidden = self._file_is_hidden
        for action in self._topology_actions:
            action.setEnabled(session is not None and not hidden)
        classes = (*self._class_actions.values(), self._fetch_class, self._repeat_class, self._write)
        for action in classes:
            action.setEnabled(not hidden)
        self._pick_layers.setEnabled(session is not None)
        picking = session is not None and self._pick_layers.isChecked()
        for action in self._class_actions.values():
            action.setEnabled(not hidden and not picking)
        for action in self._layer_actions:
            action.setEnabled(picking)
        if hidden:
            tools = (self._split, self._merge, self._redraw, self._island, self._boundary, self._new_point)
            steps = (self._forward, self._back, self._approve, self._make_list, self._restart)
            scans = (self._scan_action, self._restart_scan)
            finds = (self._next, self._previous, self._search_action, self._next_hit, self._previous_hit, self._select_hits)
            for action in (*tools, *steps, *scans, *finds, self._undo, self._redo, self._delete, self._form):
                action.setEnabled(False)
        for widget in (self._quick, self._worklist_panel, self._scan_panel, self._remarks_list, self._search, self._topology):
            widget.setEnabled(not hidden)
        self._extensions.block(hidden)
        self._fit_toolbars()  # Hvilke knapper som vises, avhenger av om flatene er dannet.
        self._file.setText(session.path.name + (" · endret" if session.modified else "") if session else "")
        name = f"{session.path.name}[*] – " if session else ""
        self.setWindowTitle(f"{name}ARDig")
        self.setWindowModified(session is not None and session.modified)
        self._backup.follow(session)

    def _zoom_to_all(self) -> None:
        extent = self._layers.curves.extent()
        extent.scale(1.05)
        self.canvas.setExtent(extent)
        self.canvas.refresh()

    def _plain_changed(self) -> None:
        """Vis bare grensene, eller alt. Valget huskes ikke til neste gang, så flatene aldri er borte uten grunn."""
        on = self._plain.isChecked()
        for action in (self._labels, self._vertices, self._remarks):
            action.setEnabled(not on)
        self._refresh_actions()
        if self._layers:
            self._layers.show_plain(on)
            self._show_background()
            self._show_kind()

    def _unformed_changed(self) -> None:
        """Vis dataene som om flatene ikke er dannet, eller flatene igjen. Valget huskes ikke til neste gang."""
        on = self._unformed.isChecked()
        if self._layers and self._layers.unformed != on:
            self._layers.show_unformed(on)
            self._show_background()
            self._show_kind()
            self.statusBar().showMessage("Viser dataene uten flater. Flatene er der fortsatt" if on else "Viser flatene igjen")

    def _signs_changed(self) -> None:
        on = self._signs.isChecked()
        QgsSettings().setValue(SIGNS, on)
        if self._layers:
            self._layers.show_signs(on)
            self._show_background()

    def _texts_changed(self) -> None:
        on = self._texts.isChecked()
        QgsSettings().setValue(TEXTS, on)
        if self._layers:
            self._layers.show_texts(on)
            self._show_background()

    def _labels_changed(self) -> None:
        on = self._labels.isChecked()
        QgsSettings().setValue(LABELS, on)
        if self._layers:
            self._layers.show_areas(on)

    def _vertices_changed(self) -> None:
        """Skjulte punkt kan fortsatt dras, og vises når pekeren er over dem."""
        on = self._vertices.isChecked()
        QgsSettings().setValue(VERTICES, on)
        if self._layers:
            self._layers.show_vertices(on)

    def _remarks_changed(self) -> None:
        QgsSettings().setValue(REMARKS, self._remarks.isChecked())
        self._show_background()

    def _layer_keys_changed(self) -> None:
        """La talltastene gjelde kartlagene, eller hurtigklassene igjen."""
        on = self._pick_layers.isChecked()
        self._refresh_actions()
        self._show_layer_keys()
        self.statusBar().showMessage("Talltastene slår kartlag av og på" if on else "Talltastene setter klassen igjen")

    def _show_layer_keys(self) -> None:
        if self.session and self._pick_layers.isChecked():
            key = self._pick_layers.shortcut().toString()
            self._layer_box.show_rows(self._background.rows[:KEYS], key)
        else:
            self._layer_box.hide()

    def _toggle_layer(self, row: int, _checked: bool = False) -> None:
        if not self._background.toggle(row):
            self.statusBar().showMessage(f"Det er ikke noe kartlag {row + 1}")

    @property
    def _file_is_hidden(self) -> bool:
        return self.session is not None and not self._background.file_shown

    def _file_hidden(self, on: bool) -> None:
        """Skjul eller vis filen som er åpen. Den kan ikke endres mens den er skjult."""
        if not self.session:
            self._background.show_file(True)
            return
        if on and self._drawing:
            self._background.show_file(True)
            self._hide_file.setChecked(False)
            self.statusBar().showMessage("Gjør ferdig det du tegner først, eller avbryt med Esc")
            return
        if on:
            self._chosen_before = self._chosen
            self._select(None)  # Lagrer også fritekst som er skrevet.
            self._stop_tool()
        self._background.show_file(not on)
        self._tool.locked = on
        self._topology.show_marks(not on)
        self._compare.view.show_lines(not on)
        self._refresh_actions()
        self._show_background()
        if not on:
            self._choose(self._chosen_before)
        self._show_surface(self._pointer)
        name = self.session.path.name
        self.statusBar().showMessage(f"{name} er skjult, og kan ikke endres før den vises igjen" if on else f"Viser {name}")

    def _show_background(self) -> None:
        hidden = self._background.hidden and self._background.has_support
        gone = self._file_is_hidden
        shown = [*(["filen er skjult"] if gone else []), *self._background.names]
        shown += ["støttelag skjult"] if hidden else []
        self._panels.set_status(self._background, ", ".join(shown) or "ingen", gone)
        self._hide_file.setChecked(gone)
        self._show_layer_keys()
        self._hide_support.setChecked(self._background.hidden)
        self._support_timer.start()
        if not self._layers:
            return
        opacity = self._background.surface_opacity
        if self._layers.surfaces.opacity() != opacity:
            self._layers.surfaces.setOpacity(opacity)
            self._layers.surfaces.triggerRepaint()
        if gone:
            self.canvas.setLayers(self._background.layers)
            return
        layers = self._layers.visible(self._remarks.isChecked())
        fills = [layer for layer in layers if layer in (self._layers.controls.fills, self._layers.surfaces)]
        lines = [layer for layer in layers if layer not in fills]
        background = self._background
        self.canvas.setLayers([*self._search.layers, *lines, *background.above, *fills, *background.below])

    def _support_hidden(self) -> None:
        on = self._hide_support.isChecked()
        self._background.hide_support(on)
        self.statusBar().showMessage(f"Støttelagene er {'skjult' if on else 'vist'}")

    def _info_changed(self) -> None:
        QgsSettings().setValue(SUPPORT_INFO, self._info_action.isChecked())
        self._show_support()

    def _show_support(self) -> None:
        """Vis hva støttelagene sier under pekeren."""
        self._support_timer.stop()
        on = self._info_action.isChecked() and self._layers and self._pointer
        reach = REACH * self.canvas.mapUnitsPerPixel()
        if not on:
            self._support_box.show_found(())
            return
        pointer = self.canvas.getCoordinateTransform().transform(self._pointer).toQPointF().toPoint()
        self._support_box.show_found(self._background.found_at(self._pointer, reach, self._words), pointer)

    def _show_surface(self, point: QgsPointXY | None) -> None:
        """Vis den valgte flaten i panelet, og ellers den under pekeren."""
        self._pointer = point
        if self._file_is_hidden:
            key = self._hide_file.shortcut().toString()
            self._surface.clear(
                "Filen er skjult, og kan ikke endres nå. Slå den på under «Kartlag»" + (f", eller trykk {key}." if key else ".")
            )
            return
        if self._tool and self._tool.dragging:
            return  # Panelet viser arealet før og etter så lenge punktet dras.
        if any(tool and tool.valid for tool in (self._split_tool, self._merge_tool, self._redraw_tool, self._island_tool)):
            return  # Panelet viser arealet slik det blir.
        if len(self._chosen) > 1:
            areas = [self._layers.areas[index] for index in self._chosen if index in self._layers.areas]
            with_remarks = sum(index in self._layers.remarks for index in self._chosen)
            self._surface.show_selection(len(self._chosen), sum(areas) if areas else None, with_remarks, self._editing)
            return
        if self._curve is not None:
            kind = object_value(self.session.document.by_serial[self._curve], "ARAVGRTYPE") or ""
            codes = self.session.specification.codes if self.session.specification else {}
            self._surface.show_boundary(self._curve, codes.get("ARAVGRTYPE", {}).get(kind, "Grense"))
            return
        index = self._selected
        if index is None and self._layers and point:
            index = self._object_at(point)
        if index is None:
            self._surface.clear()
            return
        group = self.session.document.groups[index]
        values = {key: object_value(group, key) or "" for key in ("ARTYPE", *PROPERTIES)}
        remarks = [problem.message for problem in self._layers.remarks.get(index, ())]
        area, formed = self._layers.areas.get(index), group.name == "FLATE"
        text = ("", "")
        if definition := self._free_text:
            text = self._title_of(definition.property), self._text_of(index)
        self._surface.show_surface(group.serial, values, area, remarks, self._editing, formed, text)

    def _legend_changed(self) -> None:
        on = self._legend_action.isChecked()
        QgsSettings().setValue(LEGEND, on)
        self._legend_box.setVisible(on)

    def _edit_shortcuts(self) -> None:
        ShortcutDialog(self.shortcuts, self._theme, self).exec()
        self._show_class_keys()

    def _switch_theme(self) -> None:
        theme = LIGHT if self._theme is DARK else DARK
        QgsSettings().setValue(THEME, theme.name)
        self._set_theme(theme)

    def _set_theme(self, theme) -> None:
        self._theme = theme
        apply(QApplication.instance(), theme)
        self.setStyleSheet(stylesheet(theme))
        self._color_canvas()
        for action, name in (
            (self._open, "open"),
            (self._save, "save"),
            (self._close, "close"),
            (self._undo, "undo"),
            (self._redo, "redo"),
            (self._split, "split"),
            (self._merge, "merge"),
            (self._redraw, "redraw"),
            (self._island, "island"),
            (self._boundary, "boundary"),
            (self._new_point, "point"),
            (self._form, "form"),
            (self._plain, "hide"),
            (self._unformed, "unformed"),
            (self._signs, "signs"),
            (self._texts, "texts"),
            (self._labels, "area"),
            (self._vertices, "vertices"),
            (self._remarks, "remark"),
            (self._compare_action, "compare"),
            (self._older, "back"),
            (self._newer, "skip"),
            (self._relief_action, "relief"),
            (self._street_action, "street"),
            (self._zoom_in, "plus"),
            (self._zoom_out, "minus"),
            (self._zoom, "fit"),
            (self._info_action, "info"),
            (self._legend_action, "legend"),
            (self._previous, "previous"),
            (self._next, "next"),
            (self._search_action, "search"),
            (self._previous_hit, "previous"),
            (self._next_hit, "next"),
            (self._select_hits, "select"),
            (self._edit_classes, "edit"),
            (self._approve, "check"),
            (self._back, "back"),
            (self._forward, "skip"),
            (self._make_list, "list"),
            (self._restart, "restart"),
            (self._scan_action, "scan"),
            (self._restart_scan, "restart"),
            (self._previous_fault, "previous"),
            (self._next_fault, "next"),
            (self._extensions_action, "extension"),
            (self._keys_action, "keyboard"),
            (self._theme_action, "sun" if theme is DARK else "moon"),
        ):
            action.setIcon(icon(name, theme))
            # Litt luft mellom ikon og tekst.
            action.setIconText(f" {SHORT.get(action.text(), action.text())}")
        self._scan_panel.overview.set_theme(theme)
        self._registration_fold.set_icons(icon("skip", theme, 16), icon("next", theme, 16))
        self._panels_button.setIcon(icon("panels", theme))
        for panel in self._panels.all.values():
            panel.set_icons(*(icon(name, theme, 16) for name in ("next", "skip", "more", "close")))
        self._fit_toolbars()
        self.canvas.refresh()

    def _show_scale(self, scale: float) -> None:
        # På nært hold er det få flater i kartet, så der er det tid til å finne plass til alle tallene.
        labeling = QgsLabelingEngineSettings()
        if scale > VERTEX_SCALE:
            labeling.setMaximumPolygonCandidatesPerCmSquared(LABEL_CANDIDATES)
        self.canvas.setLabelingEngineSettings(labeling)
        self._scale.setText(f"1:{scale:,.0f}".replace(",", " "))

    def _error(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _close_document(self) -> None:
        if not self._layers:
            return
        self._extensions.close_document()
        self._street.stop()
        self._stop_tool()
        self._select(None)
        self._incomplete = False
        tools = (self._tool, self._split_tool, self._merge_tool, self._redraw_tool, self._island_tool)
        for tool in (*tools, self._boundary_tool, self._point_tool):
            self.canvas.unsetMapTool(tool)
            tool.dispose()
        self.canvas.setLayers([])
        self._background.close_layers()
        self._compare.close_document()
        self._relief.close_document()
        self._show_surface(None)
        self._show_support()
        self._remarks_list.clear()
        self._search.close_document()
        self._topology.close_document()
        self._redrawing.forget()
        QgsProject.instance().removeMapLayers([layer.id() for layer in self._layers.all])
        self._pick_layers.setChecked(False)
        self.session = self._layers = self._finder = self._tool = self._worklist = self._scan = None
        self._stop_scanning()
        self._split_tool = self._merge_tool = self._redraw_tool = self._island_tool = None
        self._boundary_tool = self._point_tool = None
        gc.unfreeze()

    def dispose(self) -> None:
        """Slipp kartet før QGIS avsluttes."""
        self.canvas.stopRendering()
        self._backup.release()
        self._close_document()


def _detail(group: Group, name: str) -> str:
    try:
        return detail(group, name)
    except SosiError:
        return ""  # Står flere ganger. Da sier verktøyet fra når den skal endres.


def _and(texts: Iterable[str]) -> str:
    *first, last = texts
    return f"{', '.join(first)} og {last}" if first else last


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


def specification_for(document: Document, registry: Registry) -> Specification | None:
    """Den første kjente spesifikasjonen som har regler for flatene i filen."""
    for name in registry.specifications:
        specification = registry.load_specification(name)
        if any(
            (group.name == "FLATE" or is_area_point(group)) and specification.covers(group)
            for group in document.groups
        ):
            return specification
    return None
