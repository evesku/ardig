"""Raden til venstre, med en knapp for hver modul i ARDig."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import partial

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import QMenu, QSizePolicy, QToolBar, QToolButton, QWidget

from ..module import Module
from ..theme import Theme, icon


class ModuleBar(QToolBar):
    """Et klikk på en modul viser funksjonene og panelene i den. Funksjonene er de samme som i knappene ellers."""

    def __init__(self, modules: Iterable[Module], show_page: Callable[[QWidget], None]):
        super().__init__("Moduler")
        self.setObjectName("moduler")  # Navnet i oppsettet som huskes.
        self.setMovable(False)
        self.buttons: dict[str, QToolButton] = {}
        self._icons: dict[str, str] = {}
        for module in modules:
            button = QToolButton()
            button.setObjectName("modulebutton")
            button.setText(module.name)
            button.setToolTip(f"Funksjonene og panelene i {module.name}")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(22, 22))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setMenu(self._menu(module, show_page, button))
            self.addWidget(button)
            self.buttons[module.name] = button
            self._icons[module.name] = module.icon

    def _menu(self, module: Module, show_page: Callable[[QWidget], None], parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.setToolTipsVisible(True)
        for function in module.functions:
            if function.listed:
                menu.addAction(function.action)
        if module.pages:
            menu.addSeparator()
            menu.addAction("Paneler").setEnabled(False)
        for page in module.pages:
            menu.addAction(page.name, partial(show_page, page.content))
        return menu

    def set_theme(self, theme: Theme) -> None:
        for name, button in self.buttons.items():
            button.setIcon(icon(self._icons[name], theme, 22))
