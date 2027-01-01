"""Modulen «Kartlag»: flybildet, høydemodellene, kartene og lagene ved siden av filen."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any

from qgis.core import QgsSettings
from qgis.gui import QgsCredentialDialog
from qgis.PyQt.QtCore import QEvent, QObject, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QAction, QKeySequence

from ...extensions import Registry
from ..common import REACH
from ..keys import KeyLine
from ..module import Module, Page
from ..view.layers import reference_system
from ..workspace import Workspace
from .background import KEYS, NIB, SURFACE_MODEL, TERRAIN, BackgroundPanel, Source
from .layer_mode import LayerModeEnd
from .support import LayerBox, LayerSign, SupportBox, Words

SUPPORT_INFO = "ardig/stottelag_under_pekeren"
SUPPORT_WAIT = 80
"""Millisekunder pekeren må stå stille før støttelagene leses."""


class Maps(Module):
    name = "Kartlag"
    icon = "layers"
    file_shown = pyqtSignal(bool)
    """Filen som er åpen, er skjult eller vist igjen."""

    def __init__(self, workspace: Workspace, registry: Registry, parent: QObject):
        super().__init__(workspace, parent)
        self._chosen_before: tuple[list[int], list[int]] = [], []
        """Flatene som var valgt da filen ble skjult."""
        self._add_functions()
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
        workspace.pointer_left.connect(self._show_support)
        workspace.layer_keys_ended.connect(self._end_layer_keys)
        self.canvas.xyCoordinates.connect(lambda _point: self._support_timer.start())
        self.canvas.installEventFilter(self)

    def _add_functions(self) -> None:
        add = self.function
        self.aerial_action = add(
            "Flybilde",
            partial(self._toggle_base, NIB),
            "Vis og skjul flybildet fra Norge i bilder i kartet",
            icon="scan",
            key="flybilde",
            default="Ctrl+1",
            checkable=True,
            repeats=False,
        )
        self.relief_maps = [
            (
                add(
                    source.name,
                    partial(self._toggle_base, source),
                    f"Vis og skjul skyggerelieffet av {what} i kartet, fra den nasjonale høydemodellen til Kartverket",
                    icon=icon,
                    key=key,
                    default=default,
                    checkable=True,
                    repeats=False,
                ),
                source,
            )
            for source, what, icon, key, default in (
                (TERRAIN, "bakken", "relief", "terrengmodell", "Ctrl+6"),
                (SURFACE_MODEL, "bakken med trær og bygninger", "trees", "overflatemodell", "Ctrl+7"),
            )
        ]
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
        self.pick_layers = add(
            "Slå kartlag av og på med tall",
            self._layer_keys_changed,
            "La 1 til 9 slå lagene i «Kartlag» av og på, i stedet for å åpne modulene",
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
            action.setEnabled(False)  # Ellers kolliderer de med modulene.
        self.parent().addActions(self.layer_actions)

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.background.open(reference_system(self.session.document), self.session.path.name)

    def close(self) -> None:
        self.background.close_layers()
        self.workspace.hidden = ""
        self.support_box.show_found(())
        self.pick_layers.setChecked(False)
        self.workspace.layer_keys = False
        self._mode_end.watch(False)
        self.layer_box.hide()
        self.layer_sign.hide()

    def cleared(self) -> None:
        self._show_background()

    def refresh(self, hidden: bool) -> None:
        opened = self.session is not None
        maps = [self.aerial_action, self.services_action, *(action for action, _ in self.relief_maps)]
        for action in (self.hide_file, self.pick_layers, *maps):
            action.setEnabled(opened)
        for action in self.layer_actions:
            action.setEnabled(opened and self.workspace.layer_keys)

    def eventFilter(self, watched, event) -> bool:
        if watched is self.canvas and event.type() == QEvent.Type.Resize:
            self.support_box.place()
            self._place_layer_keys()
        return False

    # Kartlagene

    def _toggle_base(self, source: Source) -> None:
        self.background.toggle_base(source)
        self._show_maps_on()

    def _toggle_services(self) -> None:
        self.background.toggle_services()
        self._show_maps_on()

    def _show_maps_on(self) -> None:
        """Knappene skal vise det som faktisk er på, også når innloggingen avbrytes eller laget slås av i listen."""
        for action, source in ((self.aerial_action, NIB), *self.relief_maps):
            action.setChecked(self.background.is_on(source))
        self.services_action.setChecked(self.background.services_on)

    def _layer_keys_changed(self) -> None:
        """La talltastene gjelde kartlagene, eller modulene igjen."""
        on = self.workspace.layer_keys = self.pick_layers.isChecked()
        self._mode_end.watch(on)
        self.workspace.actions_outdated.emit()
        self._show_layer_keys()
        self.workspace.message.emit("Talltastene slår kartlag av og på" if on else "Talltastene åpner modulene igjen")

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
            self._chosen_before = self.workspace.chosen, self.workspace.curves
            self.workspace.select(None)  # Lagrer også fritekst som er skrevet.
            self.workspace.stop_tool()
        self.background.show_file(not on)
        self._show_hidden()
        self.file_shown.emit(not on)
        self.workspace.actions_outdated.emit()
        self._show_background()
        if not on:
            self.workspace.choose(*self._chosen_before)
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
