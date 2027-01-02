"""Det som ligger ved siden av filen: eldre og nyere flybilder, 3D og Street View."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any

from qgis.core import QgsPointXY
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QAction

from ..module import Module
from ..theme import Theme
from ..workspace import Workspace
from .arrange import Views
from .background_module import Maps
from .compare_panel import ComparePanel
from .photo_dates import PhotoDates
from .relief_panel import ReliefPanel
from .street_view import StreetView


class Visualisation(Module):
    name = "Visualisering"
    icon = "compare"

    def __init__(self, workspace: Workspace, maps: Maps, parent: QObject):
        super().__init__(workspace, parent)
        self.background = maps.background
        maps.file_shown.connect(lambda shown: self.compare.view.show_lines(shown))
        self._add_functions()
        self.street = StreetView(self.canvas, self.street_action)
        self.street.message.connect(workspace.message)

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

    def _add_functions(self) -> None:
        add = self.function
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
        # Tasten deles med «Nye forslag», som bare virker når bildene ikke vises.
        self.workspace.renewing.connect(lambda on: self.older.setEnabled(not on))
        self.compare_action.toggled.connect(self.workspace.comparing)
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
    # Modulen

    def set_theme(self, theme: Theme) -> None:
        self.maps.set_theme(theme)

    def open(self, saved: Mapping[str, Any]) -> None:
        layers = self.workspace.layers
        self.compare.open(layers.curves)
        self.photo_dates.open(layers.curves.crs().authid())
        signs = layers.signs, layers.places, layers.texts, layers.place_texts, layers.curve_texts, layers.others
        flat = [part.layer for part in signs]
        self.relief.open(layers.curves.crs().authid(), flat)

    def close(self) -> None:
        self.street.stop()
        self.compare.close_document()
        self.photo_dates.close()
        self.relief.close_document()

    def cleared(self) -> None:
        for action, turn in ((self.compare_action, self._compare_changed), (self.relief_action, self._relief_changed)):
            if action.isChecked():
                action.setChecked(False)
                turn()

    def refresh(self, hidden: bool) -> None:
        self.street_action.setEnabled(self.session is not None)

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
