"""Det som tilpasser ARDig til brukeren: paneler, hurtigtaster, utseende og pluginer."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QFileDialog, QMainWindow, QMenu, QMessageBox, QToolButton

from ...extensions import ExtensionError, Registry
from ..module import Module
from ..theme import DARK, LIGHT, Theme, icon
from ..workspace import Workspace
from .docks import Panels
from .extension_tools import ExtensionTools
from .shortcuts import ShortcutDialog, Shortcuts

THEME = "ardig/tema"


def chosen_theme() -> Theme:
    return DARK if QgsSettings().value(THEME, LIGHT.name) == DARK.name else LIGHT


class Settings(Module):
    name = "Innstillinger"
    icon = "settings"
    theme_changed = pyqtSignal(object)
    keys_changed = pyqtSignal()
    """Brukeren kan ha valgt andre hurtigtaster."""

    def __init__(self, workspace: Workspace, registry: Registry, window: QMainWindow):
        super().__init__(workspace, window)
        self.theme = chosen_theme()
        self.shortcuts = Shortcuts()
        self.panels = Panels(window)
        self._add_functions()
        self._panels_menu.addAction(self.toggle_panels)
        self.panels_button = self._add_panels_button()
        self.extensions = ExtensionTools(self.canvas, registry, self.shortcuts, window)
        self.extensions.opening.connect(lambda: workspace.tools.release_tools())
        self.extensions.changed.connect(workspace.edited)
        self.extensions.message.connect(workspace.message)
        self.extensions.left.connect(workspace.stop_tool)
        self.extensions.add_requested.connect(self._add_extension)
        workspace.tool_changed.connect(self.extensions.close)
        self.plugin_action.setMenu(self.extensions.menu)

    def _add_functions(self) -> None:
        self.keys_action = self.function("Hurtigtaster", self._edit_shortcuts, icon="keyboard", key="hurtigtaster")
        self.theme_action = self.function("Bytt mellom lyst og mørkt", self._switch_theme, icon="moon", key="tema")
        self.plugin_action = self.function("Plugin", lambda: None, icon="extension")
        self._panels_menu = QMenu(self.parent())
        self._panels_menu.aboutToShow.connect(self._fill_panels_menu)
        self.panels_action = self.function(
            "Paneler", lambda: None, "Velg hvilke paneler som vises, og hent tilbake standardoppsettet"
        )
        self.panels_action.setMenu(self._panels_menu)
        self.toggle_panels = self.function(
            "Skjul eller vis alle paneler",
            lambda: self.panels.toggle_all(),
            key="paneler",
            default="Ctrl+Tab",
            repeats=False,
            listed=False,  # Den står øverst under «Paneler».
        )

    def _add_panels_button(self) -> QToolButton:
        button = QToolButton()
        button.setText(" Paneler")
        button.setToolTip(self.panels_action.toolTip())
        button.setObjectName("panelsbutton")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setMenu(self._panels_menu)
        return button

    def load(self, extensions: Iterable[Path]) -> list[str]:
        """Last pluginene. Funksjonene i ARDig må ha fått tastene sine først. Svaret er feilene."""
        return self.extensions.load(extensions)

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.extensions.open_document(self.session, self.workspace.finder, self.workspace.layers)

    def close(self) -> None:
        self.extensions.close_document()

    def refresh(self, hidden: bool) -> None:
        self.extensions.block(hidden)

    def set_theme(self, theme: Theme) -> None:
        self.theme_action.setIcon(icon("sun" if theme is DARK else "moon", theme))
        self.panels_button.setIcon(icon("panels", theme))
        for panel in self.panels.all.values():
            panel.set_icons(*(icon(name, theme, 16) for name in ("next", "skip", "more", "close")))

    # Tilpasning

    def _fill_panels_menu(self) -> None:
        self._panels_menu.clear()
        self._panels_menu.addAction(self.toggle_panels)
        self._panels_menu.addSeparator()
        self.panels.fill_menu(self._panels_menu)

    def _edit_shortcuts(self) -> None:
        ShortcutDialog(self.shortcuts, self.theme, self.parent()).exec()
        self.keys_changed.emit()

    def _switch_theme(self) -> None:
        self.theme = LIGHT if self.theme is DARK else DARK
        QgsSettings().setValue(THEME, self.theme.name)
        self.theme_changed.emit(self.theme)

    # Pluginer

    def _add_extension(self) -> None:
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.warning(
            self.parent(),
            "Legg til plugin",
            "En plugin er Python-kode med samme tilgang til maskinen som ARDig. "
            "Den blir kjørt nå, og hver gang ARDig starter. Legg bare til pluginer du stoler på.",
            buttons.Ok | buttons.Cancel,
            buttons.Cancel,
        )
        if answer != buttons.Ok:
            return
        name, _ = QFileDialog.getOpenFileName(self.parent(), "Legg til plugin", "", "Python (*.py)")
        if name:
            self.add_extension(Path(name))

    def add_extension(self, file: Path) -> bool:
        try:
            self.extensions.add(file)
        except ExtensionError as error:
            self.error("Pluginen ble ikke lagt til", str(error))
            return False
        self.workspace.message.emit(f"{file.name} er lagt til. Verktøyene ligger under «Plugin»")
        return True
