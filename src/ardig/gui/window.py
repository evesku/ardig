"""Hovedvinduet: setter modulene sammen rundt kartet."""

from __future__ import annotations

import gc
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from qgis.core import Qgis, QgsProject
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QMainWindow,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from ..extensions import load_registry
from ..session import Session
from ..sosi import Document
from .control.module import Control
from .editing.module import Editing
from .files.module import Files
from .guide.module import Guide
from .journal import write
from .keys import show_keys
from .module import Function, Module
from .redrawing import Redrawing
from .settings.docks import LEFT, RIGHT
from .settings.module import Settings, chosen_theme
from .settings.module_bar import ModuleBar
from .settings.module_tools import ModuleTools
from .theme import Theme, apply, icon, stylesheet
from .vertices import VertexFinder
from .topology.module import Topology
from .view.layers import DocumentLayers, reference_system
from .view.module import View
from .visualisation.background_module import Maps
from .visualisation.module import Visualisation
from .workflow.module import Workflow
from .workspace import Workspace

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
        # Uten dette kan QGIS krasje mens fliser fra Norge i bilder hentes: for å vise et halvferdig
        # bakgrunnskart tegner WMS-leseren laget på nytt midt i behandlingen av et svar, og neste svar
        # kan da bli behandlet inni det forrige. Kopiene 3D tegner med, arver valget.
        flags = self.canvas.mapSettings().flags() & ~Qgis.MapSettingsFlag.RenderPartialOutput
        self.canvas.setMapSettingsFlags(flags)
        self._redrawing = Redrawing(self.canvas)
        self.resize(1280, 820)

        self.workspace = Workspace(self.canvas, self)
        self.workspace.message.connect(self.statusBar().showMessage)
        self.files = Files(self.workspace, registry, self, self)
        self.editing = Editing(self.workspace, self)
        self.topology = Topology(self.workspace, self)
        self.control = Control(self.workspace, self)
        self.workflow = Workflow(self.workspace, self)
        self.view = View(self.workspace, theme, self)
        self.maps = Maps(self.workspace, registry, self)
        self.visualisation = Visualisation(self.workspace, self.maps, self)
        self.settings = Settings(self.workspace, registry, self)
        self.guide = Guide(self.workspace, self._named_functions, self)
        self.modules: tuple[Module, ...] = (
            self.files,
            self.editing,
            self.topology,
            self.control,
            self.workflow,
            self.view,
            self.visualisation,
            self.settings,
            self.maps,
            self.guide,
        )
        """Hver av dem får vite om en endring etter dem foran, og kartlagene deres ligger øverst i samme rekkefølge."""
        in_bar = (
            self.files,
            self.maps,
            self.view,
            self.editing,
            self.topology,
            self.control,
            self.workflow,
            self.visualisation,
            self.settings,
        )
        """I rekkefølgen de står i raden til venstre, og i den rekkefølgen tallene åpner dem."""
        # Disse viser noe fra en annen modul.
        self.topology.functions += self.editing.hand_over_forming()
        self.editing.take_joining(self.topology.hand_over_joining())
        self.topology.panel.add_button(self.editing.form)
        self.editing.properties.add_form(self.settings.extensions.form)
        self.settings.extensions.opened.connect(self.editing.properties.show_form)
        self.settings.extensions.close()
        self.maps.background.file_chosen.connect(self.digitise)

        self.module_tools = ModuleTools(in_bar, self.settings.panels)
        self.module_tools.changed.connect(self._focus_panels)
        bottom = [function for function in self.guide.functions if function.action is not self.guide.search_action]
        self.module_bar = ModuleBar(in_bar, self.settings.panels.show_page, self.module_tools, bottom)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.module_bar)
        self._add_shortcuts()
        errors = [*map(str, errors), *self.settings.load(extensions)]
        self._add_panels()
        self.settings.panels.also_reset.append(self.visualisation.maps.reset)
        center = QWidget()
        column = QVBoxLayout(center)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.module_tools)
        column.addWidget(self.visualisation.maps, 1)
        self.setCentralWidget(center)
        self.module_tools.follow(center)
        commands = self.settings.shortcuts.commands.values()
        self._button_keys = show_keys(self, (command.action for command in commands))
        for label in (self.files.label, self.editing.class_label, self.view.scale):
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
        self._place_module_bar()
        self.module_tools.restore()
        if errors:
            QMessageBox.warning(self, "Pluginer som ikke ble lastet", "\n".join(errors))
        self.statusBar().showMessage(START)

    @property
    def functions(self) -> list[Function]:
        return [function for module in self.modules for function in module.functions]

    def _named_functions(self) -> list[tuple[str, Function]]:
        """Alle funksjonene, med navnet på modulen. Til «Søk»."""
        found = [(module.name, function) for module in self.modules for function in module.functions]
        return [*found, *(("Modulraden", function) for function in self.module_bar.functions)]

    def _place_module_bar(self) -> None:
        """Et oppsett fra før raden fantes, kan legge den et annet sted."""
        if self.toolBarArea(self.module_bar) != Qt.ToolBarArea.LeftToolBarArea:
            self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, self.module_bar)
        self.module_bar.show()

    # Tastene og panelene

    def _add_shortcuts(self) -> None:
        for function in (*self.module_bar.functions, *self.functions):
            if function.place:
                function.action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            (function.place or self).addAction(function.action)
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

    def _focus_panels(self, name: str, opened: bool) -> None:
        module = next(module for module in self.modules if module.name == name)
        if not module.pages:
            return
        if opened:
            self.settings.panels.focus(name, [page.content for page in module.pages], module.icon)
        else:
            self.settings.panels.release(name)

    # Filen

    @_without_cleanup()
    def open(self, path: Path, content: bytes | None = None) -> bool:
        """Åpne filen. ``content`` er innholdet fra en sikkerhetskopi."""
        found = self.files.read(path, content)
        if not found:
            return False
        self._show_document(*found)
        return True

    @_without_cleanup()
    def digitise(self, path: Path) -> bool:
        """Gjør et støttelag til filen det digitaliseres i. Den som var åpen, blir støttelag i stedet."""
        self.workspace.leaving.emit()
        if not self.workspace.ready_to_move():
            return False
        if not self.files.is_current(path) and not self.files.may_discard():
            return False
        # Brukeren kan ha lagret endringene i nettopp denne filen.
        if self.files.is_current(path):
            self.statusBar().showMessage(f"Du digitaliserer allerede i {path.name}")
            return False
        found = self.files.read(path)
        if not found:
            return False
        before = self.files.path
        self.maps.background.swap_file(path, before)
        self._show_document(*found, stay=True)
        self.files.resume()
        self.statusBar().showMessage(f"Digitaliserer i {path.name}. {before.name} er støttelag")
        return True

    def _show_document(self, session: Session, layers: DocumentLayers, finder: VertexFinder, stay: bool = False) -> None:
        """Bytt til denne filen. Med ``stay`` blir kartet på samme sted når filen har noe der."""
        self._close_document()
        write(f"Åpner {session.path.name}, {len(session.document.groups)} grupper, {len(session.problems)} feil")
        self.workspace.open(session, layers, finder)
        self._redrawing.follow(layers.all)
        QgsProject.instance().addMapLayers(layers.all, False)
        self.canvas.setDestinationCrs(reference_system(session.document))
        saved = self.files.progress()
        for module in self.modules:
            module.open(saved)
        if not stay or not self.canvas.extent().intersects(layers.curves.extent()):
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
        self.module_bar.refresh(self.workspace.layer_keys)
        self.setWindowTitle(f"{session.path.name}[*] – ARDig" if session else "ARDig")
        self.setWindowModified(session is not None and session.modified)

    def _show_layers(self) -> None:
        """Legg kartlagene fra modulene i rekkefølge."""
        layers, background = self.workspace.layers, self.maps.background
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
        for function in self.functions:
            if function.icon:
                action = function.action
                action.setIcon(icon(function.icon, theme))
                # Litt luft mellom ikon og tekst.
                action.setIconText(f" {action.text()}")
        for module in self.modules:
            module.set_theme(theme)
        self.module_bar.set_theme(theme)
        self.module_tools.set_theme(theme)
        self.canvas.refresh()

    # Vinduet

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.settings.panels.window_shown()

    def createPopupMenu(self) -> QMenu:
        """Menyen Qt viser ved høyreklikk på modulraden."""
        menu = QMenu(self)
        self.settings.panels.fill_menu(menu)
        return menu

    def closeEvent(self, event) -> None:
        write("Vinduet blir bedt om å lukke seg")
        self.workspace.leaving.emit()
        if self.files.may_discard():
            self.files.backup.remove()
            self.settings.panels.save()
            event.accept()
            write("Vinduet lukkes")
        else:
            event.ignore()

    def dispose(self) -> None:
        """Slipp kartet før QGIS avsluttes."""
        self.canvas.stopRendering()
        self.files.backup.release()
        self._close_document()
