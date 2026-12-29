"""Hvordan dataene i filen vises: flater, grenser, tall, signaturer, tegnforklaring og målestokk."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsLabelingEngineSettings, QgsSettings
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtGui import QAction, QColor
from qgis.PyQt.QtWidgets import QLabel

from ..module import Module
from ..theme import Theme
from ..workspace import Workspace
from .panels import Legend, LegendBox, MapButtons
from .style import FYSAK_CANVAS, LABEL_CANDIDATES, VERTEX_SCALE

LABELS, VERTICES, REMARKS = "ardig/arealtall", "ardig/punkter", "ardig/merknader"
SIGNS, TEXTS, LEGEND = "ardig/signaturer", "ardig/strenger", "ardig/tegnforklaring"


class View(Module):
    name = "Visning"
    icon = "eye"

    def __init__(self, workspace: Workspace, theme: Theme, parent: QObject):
        super().__init__(workspace, parent)
        self._theme = theme
        self._add_functions()
        buttons = MapButtons(self.canvas)
        for action in (self.zoom_in, self.zoom_out, self.zoom_all):
            buttons.add(action)
        self.legend = Legend()
        self.legend_box = LegendBox(self.canvas, buttons, self.legend)
        self.legend_box.setVisible(self.legend_action.isChecked())
        self.scale = QLabel()
        """Målestokken, til linjen nederst i vinduet."""
        self.canvas.scaleChanged.connect(self._show_scale)

    def _add_functions(self) -> None:
        self.plain = self._toggle(
            "Bare grenser",
            self._plain_changed,
            "Skjul flater, punkter og symboler, så bare svarte grenser ligger over flybildet",
            icon="hide",
            key="bare_grenser",
            default="B",
        )
        self.unformed = self._toggle(
            "Vis uten flater",
            self._unformed_changed,
            "Bytt mellom flatene og visningen fra FYSAK, med grenser og signaturer. Dataene endres ikke",
            icon="unformed",
            key="uten_flater",
            default="Ø",
        )
        self.signs = self._toggle(
            "Signaturer",
            self._signs_changed,
            "Vis signaturen midt i hver flate, der det er plass til den",
            SIGNS,
            icon="signs",
            key="signaturer",
            default="Å",
        )
        self.labels = self._toggle(
            "Arealtall", self.labels_changed, "", LABELS, icon="area", key="arealtall", default="A"
        )
        self.texts = self._toggle(
            "Strenger",
            self._texts_changed,
            "Vis friteksten i hver flate, der det er plass til den. Ellers viser en lilla farge at den finnes",
            TEXTS,
            icon="texts",
            key="strenger",
            default="Shift+K",
        )
        self.vertices = self._toggle(
            "Punkter",
            self._vertices_changed,
            f"Vis punktene på grensene når kartet er nærmere enn 1:{VERTEX_SCALE}",
            VERTICES,
            icon="vertices",
            key="punkter",
            default="P",
        )
        self.remarks = self._toggle(
            "Merknader", self.remarks_changed, "", REMARKS, icon="remark", key="merknader", default="M"
        )
        self.legend_action = self._toggle(
            "Tegnforklaring", self._legend_changed, "", LEGEND, False, icon="legend", key="tegnforklaring"
        )
        self.zoom_in = self.function(
            "Zoom inn", lambda: self.canvas.zoomIn(), icon="plus", key="zoom_inn", default="Ctrl++", alternative="PgUp"
        )
        self.zoom_out = self.function(
            "Zoom ut", lambda: self.canvas.zoomOut(), icon="minus", key="zoom_ut", default="Ctrl+-", alternative="PgDown"
        )
        self.zoom_all = self.function("Vis alt", self.zoom_to_all, icon="fit", key="vis_alt", default="Ctrl+0")

    def _toggle(self, text: str, call, tip: str, setting: str = "", first: bool = True, **more) -> QAction:
        """En funksjon som slår noe av og på. ``setting`` husker valget, og ``first`` gjelder til brukeren velger."""
        checked = bool(setting) and QgsSettings().value(setting, first, type=bool)
        return self.function(text, call, tip, checkable=True, checked=checked, **more)

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        layers = self.workspace.layers
        layers.show_plain(self.plain.isChecked())
        self.unformed.setChecked(False)
        layers.show_signs(self.signs.isChecked())
        layers.show_texts(self.texts.isChecked())
        self.labels_changed()
        self._vertices_changed()
        self._show_kind()

    def update(self, changed: set[int]) -> None:
        self._show_kind()

    def cleared(self) -> None:
        self.legend.fill(set())
        self._color_canvas()

    def refresh(self, hidden: bool) -> None:
        opened = self.session is not None
        surfaces = opened and self.workspace.layers.surfaces.featureCount() > 0
        if opened and not surfaces and self.unformed.isChecked():
            self.unformed.setChecked(False)  # Nå er dataene slik. Dannes flatene, skal de vises.
            self._unformed_changed()
        self.texts.setEnabled(not self.plain.isChecked())
        for action in (self.unformed, self.signs):
            action.setEnabled((surfaces or not opened) and not self.plain.isChecked())
        for action in (self.zoom_in, self.zoom_out, self.zoom_all):
            action.setEnabled(opened)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._color_canvas()

    # Det som vises

    def _plain_changed(self) -> None:
        """Vis bare grensene, eller alt. Valget huskes ikke til neste gang, så flatene aldri er borte uten grunn."""
        on = self.plain.isChecked()
        for action in (self.labels, self.vertices, self.remarks):
            action.setEnabled(not on)
        self.workspace.actions_outdated.emit()
        if self.workspace.layers:
            self.workspace.layers.show_plain(on)
            self.layers_changed.emit()
            self._show_kind()

    def _unformed_changed(self) -> None:
        """Vis dataene som om flatene ikke er dannet, eller flatene igjen. Valget huskes ikke til neste gang."""
        on = self.unformed.isChecked()
        if self.workspace.layers and self.workspace.layers.unformed != on:
            self.workspace.layers.show_unformed(on)
            self.layers_changed.emit()
            self._show_kind()
            self.workspace.message.emit("Viser dataene uten flater. Flatene er der fortsatt" if on else "Viser flatene igjen")

    def _signs_changed(self) -> None:
        on = self.signs.isChecked()
        QgsSettings().setValue(SIGNS, on)
        if self.workspace.layers:
            self.workspace.layers.show_signs(on)
            self.layers_changed.emit()

    def _texts_changed(self) -> None:
        on = self.texts.isChecked()
        QgsSettings().setValue(TEXTS, on)
        if self.workspace.layers:
            self.workspace.layers.show_texts(on)
            self.layers_changed.emit()

    def labels_changed(self) -> None:
        on = self.labels.isChecked()
        QgsSettings().setValue(LABELS, on)
        if self.workspace.layers:
            self.workspace.layers.show_areas(on)

    def _vertices_changed(self) -> None:
        """Skjulte punkt kan fortsatt dras, og vises når pekeren er over dem."""
        on = self.vertices.isChecked()
        QgsSettings().setValue(VERTICES, on)
        if self.workspace.layers:
            self.workspace.layers.show_vertices(on)

    def remarks_changed(self) -> None:
        QgsSettings().setValue(REMARKS, self.remarks.isChecked())
        self.layers_changed.emit()

    def _legend_changed(self) -> None:
        on = self.legend_action.isChecked()
        QgsSettings().setValue(LEGEND, on)
        self.legend_box.setVisible(on)

    def _show_kind(self) -> None:
        """Vis det som avhenger av om flatene er dannet: tegnforklaringen, bakgrunnen og verktøyene."""
        layers = self.workspace.layers
        filled = layers.surfaces.featureCount() and not layers.plain and not layers.unformed
        marks = () if layers.plain else layers.controls.used
        self.legend.fill(layers.area_types if filled else set(), layers.strokes, marks)
        self._color_canvas()

    def _color_canvas(self) -> None:
        """Svarte grenser og strekene fra FYSAK synes ikke på en mørk bakgrunn."""
        gray = self.workspace.layers and (self.workspace.layers.fysak or self.workspace.layers.plain)
        self.canvas.setCanvasColor(QColor(FYSAK_CANVAS if gray else self._theme.canvas))

    def zoom_to_all(self) -> None:
        extent = self.workspace.layers.curves.extent()
        extent.scale(1.05)
        self.canvas.setExtent(extent)
        self.canvas.refresh()

    def _show_scale(self, scale: float) -> None:
        # På nært hold er det få flater i kartet, så der er det tid til å finne plass til alle tallene.
        labeling = QgsLabelingEngineSettings()
        if scale > VERTEX_SCALE:
            labeling.setMaximumPolygonCandidatesPerCmSquared(LABEL_CANDIDATES)
        self.canvas.setLabelingEngineSettings(labeling)
        self.scale.setText(f"1:{scale:,.0f}".replace(",", " "))
