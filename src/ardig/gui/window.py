"""Hovedvinduet: setter modulene sammen rundt kartet."""

from __future__ import annotations

import gc
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from qgis.core import QgsProject
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QToolBar,
    QToolButton,
    QWidget,
)

from ..extensions import load_registry
from ..sosi import Document
from .control.module import Control
from .editing.module import Editing
from .files.module import Files
from .keys import show_keys
from .module import Function, Module
from .redrawing import Redrawing
from .settings.docks import LEFT, RIGHT
from .settings.module import Settings, chosen_theme
from .settings.module_bar import ModuleBar
from .theme import Theme, apply, icon, stylesheet
from .view.layers import reference_system
from .view.module import View
from .visualisation.module import Visualisation
from .workflow.module import Workflow
from .workspace import Workspace

FILE_ROOM = 80
"""Ekstra plass til filnavnet før knappene får tekst."""
SHORT = {"Vis uten flater": "Uten flater", "Støttelag under pekeren": "Støttelaginfo"}
"""Kortere navn på knappene, der linjen sier resten."""
START = "Åpne en SOSI-fil for å begynne"
PLACES = {
    "arbeidsliste": {"side": LEFT, "size": (360, 360)},
    "skanning": {"beside": "arbeidsliste"},
    "merknader": {"beside": "arbeidsliste"},
    "sok": {"beside": "arbeidsliste"},
    "topologi": {"beside": "arbeidsliste"},
    "kartlag": {"side": LEFT, "size": (360, 370)},
    "egenskaper": {"side": RIGHT, "size": (320, 465), "scrolls": False},
    "hurtigklasser": {"side": RIGHT, "size": (320, 265)},
}
"""Hvor panelene ligger i standardoppsettet, i rekkefølgen fanene får."""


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
        theme = chosen_theme()
        # Knapper som lages før skriften er satt, kan beholde størrelsen fra systemet.
        apply(QApplication.instance(), theme)
        registry, errors = load_registry()

        self.canvas = QgsMapCanvas(self)
        self.canvas.enableAntiAliasing(True)
        self.canvas.setFrameShape(QFrame.Shape.NoFrame)
        # Bakgrunnskartet skal ikke hentes på nytt når en grense flyttes.
        self.canvas.setCachingEnabled(True)
        self.canvas.setParallelRenderingEnabled(True)
        self._redrawing = Redrawing(self.canvas)
        self.resize(1280, 820)

        self.workspace = Workspace(self.canvas, self)
        self.workspace.message.connect(self.statusBar().showMessage)
        self.files = Files(self.workspace, registry, self, self)
        self.editing = Editing(self.workspace, self)
        self.control = Control(self.workspace, self)
        self.workflow = Workflow(self.workspace, self)
        self.view = View(self.workspace, theme, self)
        self.visualisation = Visualisation(self.workspace, registry, self)
        self.settings = Settings(self.workspace, registry, self)
        self.modules: tuple[Module, ...] = (
            self.files,
            self.editing,
            self.control,
            self.workflow,
            self.view,
            self.visualisation,
            self.settings,
        )
        """I rekkefølgen de står i raden til venstre. Hver av dem får vite om en endring etter dem foran."""
        # Disse to viser noe fra en annen modul.
        self.control.topology.add_button(self.editing.form)
        self.editing.properties.add_form(self.settings.extensions.form)
        self.settings.extensions.opened.connect(self.editing.properties.show_form)
        self.settings.extensions.close()

        self._add_edit_bar()
        self._add_view_bar()
        self.module_bar = ModuleBar(self.modules, self.settings.panels.show_page)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.module_bar)
        self._add_shortcuts()
        errors = [*map(str, errors), *self.settings.load(extensions)]
        self._add_panels()
        self.setCentralWidget(self.visualisation.maps)
        commands = self.settings.shortcuts.commands.values()
        self._button_keys = show_keys(self, (command.action for command in commands))
        for label in (self.editing.class_label, self.view.scale):
            self.statusBar().addPermanentWidget(label)
        self.statusBar().setSizeGripEnabled(False)

        self.workspace.edited.connect(self._update)
        self.workspace.actions_outdated.connect(self._refresh)
        self.settings.theme_changed.connect(self._set_theme)
        self.settings.keys_changed.connect(self.editing.show_class_keys)
        for module in self.modules:
            module.layers_changed.connect(self._show_layers)
            module.state_changed.connect(self.files.save_progress)
            module.cleared()
        self._set_theme(theme)
        self._refresh()
        self.settings.panels.start()
        self._place_bars()
        if errors:
            QMessageBox.warning(self, "Pluginer som ikke ble lastet", "\n".join(errors))
        self.statusBar().showMessage(START)

    @property
    def _functions(self) -> list[Function]:
        return [function for module in self.modules for function in module.functions]

    # Linjene med knapper

    def _add_bar(self, name: str, key: str) -> QToolBar:
        bar = self.addToolBar(name)
        bar.setObjectName(key)  # Navnet i oppsettet som huskes.
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        return bar

    def _add_edit_bar(self) -> None:
        """Den øverste linjen, som endrer dataene."""
        files, editing, settings = self.files, self.editing, self.settings
        bar = self._bar = self._add_bar("Fil og redigering", "verktoylinje")
        bar.addActions([files.open_action, files.save_action])
        bar.addSeparator()
        bar.addActions([editing.undo_action, editing.redo_action])
        bar.addSeparator()
        bar.addActions([*editing.drawing_actions, editing.form])
        bar.addWidget(files.label)
        choices = (settings.plugin_action, settings.keys_action, settings.theme_action)
        bar.addActions(choices)
        for action in choices:
            bar.widgetForAction(action).setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        bar.widgetForAction(settings.plugin_action).setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

    def _add_view_bar(self) -> None:
        """Linjen under verktøyene. Den øverste endrer dataene, og denne endrer bare hva som vises."""
        view, pictures = self.view, self.visualisation
        self._views = (
            (view.plain, view.unformed),
            (view.signs, view.labels, view.texts, view.vertices, view.remarks),
            (pictures.info, view.legend_action),
            (pictures.compare_action, pictures.relief_action, pictures.street_action),
        )
        """Måten flatene vises på, det som står i dem, forklaringer og bilder ved siden av."""
        self.addToolBarBreak()
        bar = self._view_bar = self._add_bar("Visning", "visning")
        for number, actions in enumerate(self._views):
            if number:
                bar.addSeparator()
            bar.addActions(actions)
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(space)
        button = self.settings.panels_button
        bar.addWidget(button)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    def _place_bars(self) -> None:
        """Et oppsett fra før en linje fantes, kan legge den et annet sted."""
        if not self.toolBarBreak(self._view_bar):
            self.insertToolBarBreak(self._view_bar)
        if self.toolBarArea(self.module_bar) != Qt.ToolBarArea.LeftToolBarArea:
            self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.module_bar)
        self.module_bar.show()

    def _fit_toolbars(self) -> None:
        """I et smalt vindu får knappene bare ikon, og verktøyene som endrer dataene, beholder teksten lengst."""
        editing = self.editing
        files = (self.files.open_action, self.files.save_action, editing.undo_action, editing.redo_action)
        tools = (*editing.drawing_actions, editing.form)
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

    # Tastene og panelene

    def _add_shortcuts(self) -> None:
        for function in self._functions:
            self.addAction(function.action)
            function.action.setIconVisibleInMenu(False)
            if function.key:
                self.settings.shortcuts.add(function.key, function.action, function.default, function.alternative)

    def _add_panels(self) -> None:
        panels = self.workspace.pages = self.settings.panels
        pages = {page.key: page for module in self.modules for page in module.pages}
        for key, place in PLACES.items():
            page = pages.pop(key)
            panels.add(key, page.name, page.content, **place)
            panels.set_status(page.content, page.status)
        assert not pages, f"Panelene {', '.join(pages)} mangler plass"
        self.editing.show_class_keys()

    # Filen

    @_without_cleanup()
    def open(self, path: Path, content: bytes | None = None) -> bool:
        """Åpne filen. ``content`` er innholdet fra en sikkerhetskopi."""
        found = self.files.read(path, content)
        if not found:
            return False
        session, layers, finder = found
        self._close_document()
        self.workspace.open(session, layers, finder)
        self._redrawing.follow(layers.all)
        QgsProject.instance().addMapLayers(layers.all, False)
        self.canvas.setDestinationCrs(reference_system(session.document))
        saved = self.files.progress()
        for module in self.modules:
            module.open(saved)
        self.view.zoom_to_all()
        self._refresh()

        text = f"{layers.surfaces.featureCount()} flater, {len(session.problems)} feil"
        if count := layers.points.featureCount():
            text += f". {count} punkt uten flate"
        if layers.hidden:
            text += f". {layers.hidden} flater kan ikke vises"
        if session.specification:
            text += f". Merknader fra {session.specification.name}: {len(layers.remarks)}"
        text += ". Klikk på en grense for å velge den, og dra i et punkt på den for å flytte det"
        if not self.canvas.mapSettings().destinationCrs().isValid():
            text += ". Kartlag krever at filen oppgir EUREF89 UTM"
        self.statusBar().showMessage(text)
        # Uten dette kan Pythons minneopprydding gi rykk når et punkt dras.
        gc.collect()
        gc.freeze()
        return True

    def close_file(self) -> bool:
        """Lukk filen, og vis vinduet slik det er før en fil åpnes. False betyr at brukeren avbrøt."""
        self.workspace.leaving.emit()
        if not self.workspace.session or not self.files.may_discard():
            return False
        name = self.workspace.session.path.name
        self._close_document()
        for module in self.modules:
            for page in module.pages:
                self.settings.panels.set_status(page.content, page.status)
            module.cleared()
        self._refresh()  # Fjerner også sikkerhetskopien.
        self.canvas.refresh()
        self.statusBar().showMessage(f"{name} er lukket. {START}")
        return True

    def _close_document(self) -> None:
        layers = self.workspace.layers
        if not layers:
            return
        self.workspace.stop_tool()
        self.workspace.select(None)
        self.canvas.setLayers([])
        # Pluginene og bildene slipper kartet før verktøyene de står ved siden av.
        for module in reversed(self.modules):
            module.close()
        self._redrawing.forget()
        QgsProject.instance().removeMapLayers([layer.id() for layer in layers.all])
        self.workspace.close()
        gc.unfreeze()

    def offer_backups(self) -> bool:
        """Spør om endringer fra en ARDig som ikke ble avsluttet riktig. True når en kopi er åpnet."""
        return self.files.offer_backups()

    def progress(self) -> dict[str, Any]:
        return {name: state for module in self.modules for name, state in module.state().items()}

    # Det som vises

    def _update(self, before: Document) -> None:
        """Filen er endret. ``before`` er dokumentet slik det var."""
        changed = self.workspace.update(before)
        for module in self.modules:
            module.update(changed)
        self.workspace.keep_chosen(changed)
        self.workspace.description_outdated.emit()
        self._refresh()

    def _refresh(self) -> None:
        """Slå funksjonene av og på."""
        session, hidden = self.workspace.session, bool(self.workspace.hidden)
        for module in self.modules:
            module.refresh(hidden)
        self._fit_toolbars()  # Hvilke knapper som vises, avhenger av om flatene er dannet.
        self.setWindowTitle(f"{session.path.name}[*] – ARDig" if session else "ARDig")
        self.setWindowModified(session is not None and session.modified)

    def _show_layers(self) -> None:
        """Legg kartlagene fra modulene i rekkefølge."""
        layers, background = self.workspace.layers, self.visualisation.background
        if not layers:
            return
        if self.workspace.hidden:
            self.canvas.setLayers(background.layers)
            return
        shown = layers.visible(self.view.remarks.isChecked())
        fills = [layer for layer in shown if layer in (layers.controls.fills, layers.surfaces)]
        lines = [layer for layer in shown if layer not in fills]
        top = [layer for module in self.modules for layer in module.layers]
        self.canvas.setLayers([*top, *lines, *background.above, *fills, *background.below])

    def _set_theme(self, theme: Theme) -> None:
        apply(QApplication.instance(), theme)
        self.setStyleSheet(stylesheet(theme))
        for function in self._functions:
            if function.icon:
                action = function.action
                action.setIcon(icon(function.icon, theme))
                # Litt luft mellom ikon og tekst.
                action.setIconText(f" {SHORT.get(action.text(), action.text())}")
        for module in self.modules:
            module.set_theme(theme)
        self.module_bar.set_theme(theme)
        self._fit_toolbars()
        self.canvas.refresh()

    # Vinduet

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_toolbars()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.settings.panels.window_shown()

    def createPopupMenu(self) -> QMenu:
        """Menyen Qt viser ved høyreklikk på verktøylinjen."""
        menu = QMenu(self)
        self.settings.panels.fill_menu(menu)
        return menu

    def closeEvent(self, event) -> None:
        self.workspace.leaving.emit()
        if self.files.may_discard():
            self.files.backup.remove()
            self.settings.panels.save()
            event.accept()
        else:
            event.ignore()

    def dispose(self) -> None:
        """Slipp kartet før QGIS avsluttes."""
        self.canvas.stopRendering()
        self.files.backup.release()
        self._close_document()
