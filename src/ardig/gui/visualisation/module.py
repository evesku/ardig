"""Det som ligger under og ved siden av filen: kartlag, flybilder, 3D og Street View."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any

from qgis.core import QgsPointXY, QgsSettings
from qgis.gui import QgsCredentialDialog
from qgis.PyQt.QtCore import QEvent, QObject, Qt, QTimer
from qgis.PyQt.QtGui import QAction, QKeySequence

from ...extensions import Registry
from ..common import REACH
from ..keys import KeyLine
from ..module import Module, Page
from ..theme import Theme
from ..view.layers import reference_system
from ..workspace import Workspace
from .arrange import Views
from .background import KEYS, BackgroundPanel
from .compare_panel import ComparePanel
from .photo_dates import PhotoDates
from .relief_panel import ReliefPanel
from .street_view import StreetView
from .layer_mode import LayerModeEnd
from .support import LayerBox, LayerSign, SupportBox, Words

SUPPORT_INFO = "ardig/stottelag_under_pekeren"
SUPPORT_WAIT = 80
"""Millisekunder pekeren må stå stille før støttelagene leses."""


class Visualisation(Module):
    name = "Visualisering"
    icon = "layers"

    def __init__(self, workspace: Workspace, registry: Registry, parent: QObject):
        super().__init__(workspace, parent)
        self._chosen_before: list[int] = []
        """Flatene som var valgt da filen ble skjult."""
        self._add_functions()
        self.street = StreetView(self.canvas, self.street_action)
        self.street.message.connect(workspace.message)

        # Uten denne spør QGIS om hovedpassord og innlogging i terminalen.
        self._credentials = QgsCredentialDialog(parent)
        self.background = BackgroundPanel(self.canvas)
        self.background.changed.connect(self._show_background)
        self.background.file_toggled.connect(lambda on: self._file_hidden(not on))
        self.background.message.connect(workspace.message)
        lines = [
            KeyLine((self.hide_file, "Skjul filen"), (self.hide_support, "Skjul støttelag")),
            KeyLine((self.pick_layers, "Slå av og på med 1–9")),
        ]
        for place, line in enumerate(lines, 1):
            self.background.layout().insertWidget(place, line)
        self.pages.append(Page("kartlag", "Kartlag", self.background))

        self.layer_box = LayerBox(self.canvas)
        self.layer_sign = LayerSign(self.canvas)
        self._mode_end = LayerModeEnd(self.pick_layers, self)
        self._mode_end.other_used.connect(self._end_layer_keys)
        self.support_box = SupportBox(self.canvas)
        self._support_timer = QTimer(self)
        self._support_timer.setSingleShot(True)
        self._support_timer.setInterval(SUPPORT_WAIT)
        self._support_timer.timeout.connect(self._show_support)
        specifications = [registry.load_specification(name) for name in registry.specifications]
        self._words = Words(
            {name: codes for spec in specifications for name, codes in spec.codes.items()},
            {name: title for spec in specifications for name, title in spec.titles.items()},
        )

        self.compare = ComparePanel(self.canvas, self.background.login, self.background.log_in)
        self.compare.add_button(self.older)
        self.compare.add_button(self.newer)
        self.compare.message.connect(workspace.message)
        self.compare.date_chosen.connect(workspace.photo_date_chosen)
        self.compare.hide()
        self.photo_dates = PhotoDates(self.canvas, self.background.login, self)
        self.photo_dates.found.connect(workspace.photo_dates_found)
        workspace.photo_dates_wanted.connect(self.photo_dates.want)
        self.relief = ReliefPanel(self.canvas)
        self.relief.message.connect(workspace.message)
        self.relief.view.pointed.connect(self._point_in_relief)
        self.relief.view.clicked.connect(self._click_in_relief)
        self.relief.hide()
        self.maps = Views()
        """Kartet og bildene ved siden av."""
        self.maps.fill(
            ("compare", "Flybilder", self.compare, partial(self._close_view, self.compare_action)),
            ("relief", "3D", self.relief, partial(self._close_view, self.relief_action)),
            ("map", "Kart", self.canvas, None),
        )

        workspace.chosen_changed.connect(self._show_chosen_in_relief)
        workspace.curve_changed.connect(self._show_chosen_in_relief)
        workspace.pointer_left.connect(self._show_support)
        workspace.layer_keys_ended.connect(self._end_layer_keys)
        self.canvas.xyCoordinates.connect(lambda _point: self._support_timer.start())
        self.canvas.installEventFilter(self)

    def _add_functions(self) -> None:
        add = self.function
        self.info = add(
            "Støttelag under pekeren",
            self._info_changed,
            "Vis hva støttelagene sier der pekeren er",
            icon="info",
            key="stottelag_info",
            default="I",
            checkable=True,
            checked=QgsSettings().value(SUPPORT_INFO, True, type=bool),
        )
        self.aerial_action = add(
            "Flybilde",
            self._toggle_aerial,
            "Vis og skjul flybildet fra Norge i bilder i kartet",
            icon="scan",
            key="flybilde",
            default="Ctrl+1",
            checkable=True,
            repeats=False,
        )
        self.compare_action = add(
            "Sammenlign",
            self._compare_changed,
            "Vis eldre og nyere flybilder ved siden av kartet",
            icon="compare",
            key="sammenlign",
            default="Ctrl+2",
            alternative="W",
            checkable=True,
        )
        self.older = add(
            "Eldre bilde",
            lambda: self.compare.step(1),
            "Vis et eldre flybilde ved siden av kartet",
            icon="back",
            key="eldre_bilde",
            default="Q",
        )
        self.newer = add(
            "Nyere bilde",
            lambda: self.compare.step(-1),
            "Vis et nyere flybilde ved siden av kartet",
            icon="skip",
            key="nyere_bilde",
            default="E",
        )
        self.relief_action = add(
            "3D",
            self._relief_changed,
            "Vis kartet i 3D, over terrenget fra Kartverket",
            icon="relief",
            key="3d",
            default="Ctrl+3",
            checkable=True,
            repeats=False,
        )
        self.services_action = add(
            "WMS/WMTS",
            self._toggle_services,
            "Vis og skjul kartene du har lagt til fra WMS og WMTS. Er det ingen, kan du legge til et",
            icon="layers",
            key="wms",
            default="Ctrl+4",
            checkable=True,
            repeats=False,
        )
        self.street_action = add(
            "Street View",
            lambda: self.street.use(self.workspace.pointer),
            "Åpne Google Street View i nettleseren, der pekeren er. Fra knappen klikker du i kartet etterpå",
            icon="street",
            key="street_view",
            default="Ctrl+5",
            alternative="Æ",
            checkable=True,
            mode=True,
            repeats=False,
        )
        self.pick_layers = add(
            "Slå kartlag av og på med tall",
            self._layer_keys_changed,
            "La 1 til 9 slå lagene i «Kartlag» av og på, i stedet for å sette klassen",
            key="velg_kartlag",
            default="X",
            checkable=True,
            mode=True,
        )
        self.hide_file = add(
            "Skjul filen",
            lambda: self._file_hidden(self.hide_file.isChecked()),
            "Skjul og vis filen du jobber i. Den kan ikke endres mens den er skjult",
            key="skjul_filen",
            default="H",
            checkable=True,
        )
        self.hide_support = add(
            "Skjul støttelag",
            self._support_hidden,
            "Skjul og vis lagene du har lagt til, uten å slå dem av",
            key="stottelag",
            default="L",
            checkable=True,
        )
        self.layer_actions = [
            QAction(f"Kartlag {number}", self.parent(), triggered=partial(self._toggle_layer, number - 1))
            for number in range(1, KEYS + 1)
        ]
        for number, action in enumerate(self.layer_actions, 1):
            action.setShortcut(QKeySequence(str(number)))
            action.setAutoRepeat(False)
            action.setEnabled(False)  # Ellers kolliderer de med hurtigklassene.
        self.parent().addActions(self.layer_actions)

    # Modulen

    def set_theme(self, theme: Theme) -> None:
        self.maps.set_theme(theme)

    def open(self, saved: Mapping[str, Any]) -> None:
        layers = self.workspace.layers
        self.background.open(reference_system(self.session.document), self.session.path.name)
        self.compare.open(layers.curves)
        self.photo_dates.open(layers.curves.crs().authid())
        signs = layers.signs, layers.places, layers.texts, layers.place_texts, layers.curve_texts, layers.others
        flat = [part.layer for part in signs]
        self.relief.open(layers.curves.crs().authid(), flat)

    def close(self) -> None:
        self.street.stop()
        self.background.close_layers()
        self.workspace.hidden = ""
        self.compare.close_document()
        self.photo_dates.close()
        self.relief.close_document()
        self.support_box.show_found(())
        self.pick_layers.setChecked(False)
        self.workspace.layer_keys = False
        self._mode_end.watch(False)
        self.layer_box.hide()
        self.layer_sign.hide()

    def cleared(self) -> None:
        for action, turn in ((self.compare_action, self._compare_changed), (self.relief_action, self._relief_changed)):
            if action.isChecked():
                action.setChecked(False)
                turn()
        self._show_background()

    def refresh(self, hidden: bool) -> None:
        opened = self.session is not None
        for action in (self.hide_file, self.street_action, self.pick_layers, self.aerial_action, self.services_action):
            action.setEnabled(opened)
        for action in self.layer_actions:
            action.setEnabled(opened and self.workspace.layer_keys)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.canvas and event.type() == QEvent.Type.Resize:
            self.support_box.place()
            self._place_layer_keys()
        return False

    # Bildene ved siden av

    def _compare_changed(self) -> None:
        on = self.compare.turn(self.compare_action.isChecked())
        self.compare_action.setChecked(on)
        self.maps.update_views()

    def _relief_changed(self) -> None:
        on = self.relief.turn(self.relief_action.isChecked())
        self.relief_action.setChecked(on)
        self.maps.update_views()
        if on:
            self._show_chosen_in_relief()

    def _close_view(self, action: QAction) -> None:
        """Krysset i overskriften gjør det samme som å slå av funksjonen."""
        action.trigger()

    def _point_in_relief(self, place: QgsPointXY | None) -> None:
        self.compare.view.point(place)
        if self.workspace.layers and not self.workspace.drawing:
            self.workspace.point_at(place)

    def _click_in_relief(self, place: QgsPointXY, adding: bool) -> None:
        """Velg det samme som et klikk på stedet i kartet ville gjort. Tegningen foregår bare i kartet."""
        if not self.workspace.click(place, adding):
            self.workspace.message.emit("Avslutt verktøyet med Esc før du velger i 3D")

    def _show_chosen_in_relief(self) -> None:
        self.relief.show_chosen([self.workspace.outline.asGeometry(), self.workspace.curve_band.asGeometry()])

    # Kartlagene

    def _toggle_aerial(self) -> None:
        self.background.toggle_aerial()
        self._show_maps_on()

    def _toggle_services(self) -> None:
        self.background.toggle_services()
        self._show_maps_on()

    def _show_maps_on(self) -> None:
        """Knappene skal vise det som faktisk er på, også når innloggingen avbrytes eller laget slås av i listen."""
        self.aerial_action.setChecked(self.background.aerial_on)
        self.services_action.setChecked(self.background.services_on)

    def _layer_keys_changed(self) -> None:
        """La talltastene gjelde kartlagene, eller hurtigklassene igjen."""
        on = self.workspace.layer_keys = self.pick_layers.isChecked()
        self._mode_end.watch(on)
        self.workspace.actions_outdated.emit()
        self._show_layer_keys()
        self.workspace.message.emit("Talltastene slår kartlag av og på" if on else "Talltastene setter klassen igjen")

    def _end_layer_keys(self) -> None:
        self.pick_layers.setChecked(False)
        self._layer_keys_changed()

    def _show_layer_keys(self) -> None:
        if self.session and self.workspace.layer_keys:
            key = self.pick_layers.shortcut().toString()
            self.layer_box.show_rows(self.background.rows[:KEYS])
            self.layer_sign.show_key(key)
            self._place_layer_keys()
        else:
            self.layer_box.hide()
            self.layer_sign.hide()

    def _place_layer_keys(self) -> None:
        """Merket øverst midt i kartet, og listen til høyre. I et smalt kart må listen ligge under merket."""
        self.layer_sign.place()
        self.layer_box.place()
        sign = self.layer_sign.geometry()
        if not self.layer_sign.isHidden() and sign.intersects(self.layer_box.geometry()):
            self.layer_box.move(self.layer_box.x(), sign.bottom() + sign.top())

    def _toggle_layer(self, row: int, _checked: bool = False) -> None:
        if not self.background.toggle(row):
            self.workspace.message.emit(f"Det er ikke noe kartlag {row + 1}")

    def _support_hidden(self) -> None:
        on = self.hide_support.isChecked()
        self.background.hide_support(on)
        self.workspace.message.emit(f"Støttelagene er {'skjult' if on else 'vist'}")

    def _show_background(self) -> None:
        hidden = self.background.hidden and self.background.has_support
        self._show_maps_on()
        self._show_hidden()
        gone = bool(self.workspace.hidden)
        shown = [*(["filen er skjult"] if gone else []), *self.background.names]
        shown += ["støttelag skjult"] if hidden else []
        self.workspace.pages.set_status(self.background, ", ".join(shown) or "ingen", gone)
        self.hide_file.setChecked(gone)
        self._show_layer_keys()
        self.hide_support.setChecked(self.background.hidden)
        self._support_timer.start()
        if not self.workspace.layers:
            self.layers_changed.emit()
            return
        opacity = self.background.surface_opacity
        if self.workspace.layers.surfaces.opacity() != opacity:
            self.workspace.layers.surfaces.setOpacity(opacity)
            self.workspace.layers.surfaces.triggerRepaint()
        self.layers_changed.emit()

    # Filen

    def _show_hidden(self) -> None:
        """La de andre modulene få vite om filen er skjult, og hvordan den kan vises igjen."""
        self.workspace.hidden = ""
        if self.session and not self.background.file_shown:
            key = self.hide_file.shortcut().toString()
            text = "Filen er skjult, og kan ikke endres nå. Slå den på under «Kartlag»"
            self.workspace.hidden = text + (f", eller trykk {key}." if key else ".")

    def _file_hidden(self, on: bool) -> None:
        """Skjul eller vis filen som er åpen. Den kan ikke endres mens den er skjult."""
        if not self.session:
            self.background.show_file(True)
            return
        if on and self.workspace.drawing:
            self.background.show_file(True)
            self.hide_file.setChecked(False)
            self.workspace.message.emit("Gjør ferdig det du tegner først, eller avbryt med Esc")
            return
        if on:
            self._chosen_before = self.workspace.chosen
            self.workspace.select(None)  # Lagrer også fritekst som er skrevet.
            self.workspace.stop_tool()
        self.background.show_file(not on)
        self._show_hidden()
        self.compare.view.show_lines(not on)
        self.workspace.actions_outdated.emit()
        self._show_background()
        if not on:
            self.workspace.choose(self._chosen_before)
        self.workspace.description_outdated.emit()
        name = self.session.path.name
        self.workspace.message.emit(f"{name} er skjult, og kan ikke endres før den vises igjen" if on else f"Viser {name}")

    # Støttelag under pekeren

    def _info_changed(self) -> None:
        QgsSettings().setValue(SUPPORT_INFO, self.info.isChecked())
        self._show_support()

    def _show_support(self) -> None:
        """Vis hva støttelagene sier under pekeren."""
        self._support_timer.stop()
        on = self.info.isChecked() and self.workspace.layers and self.workspace.pointer
        reach = REACH * self.canvas.mapUnitsPerPixel()
        if not on:
            self.support_box.show_found(())
            return
        pointer = self.canvas.getCoordinateTransform().transform(self.workspace.pointer).toQPointF().toPoint()
        self.support_box.show_found(self.background.found_at(self.workspace.pointer, reach, self._words), pointer)
