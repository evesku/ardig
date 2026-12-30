"""Raden til venstre, med en knapp for hver modul i ARDig."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import partial

from qgis.PyQt.QtCore import QEvent, QPoint, QSize, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import QMenu, QSizePolicy, QToolBar, QToolButton, QWidget

from ..keys import KeyLabel
from ..module import Function, Module
from ..theme import Theme, icon
from .shortcuts import pressed


MENU_KEYS = {
    QKeySequence(getattr(Qt.Key, f"Key_{name}"))
    for name in ("Up", "Down", "Left", "Right", "Home", "End", "Return", "Enter", "Space", "Tab", "Escape")
}
"""Tastene som brukes til å velge i menyen."""


class CornerKey(KeyLabel):
    """Tasten til modulen, i hjørnet ved siden av ikonet. En lang tast står bare i forklaringen."""

    def __init__(self, button: QToolButton, action: QAction):
        super().__init__(button, action)
        button.installEventFilter(self)
        self.fit()

    def fit(self) -> None:
        button, size = self.parentWidget(), self.sizeHint()
        if not isinstance(button, QToolButton):
            return
        room = (button.width() - button.iconSize().width()) // 2 - 2
        self.setGeometry(button.width() - size.width() - 2, 4, size.width(), size.height())
        self.setVisible(bool(self.text()) and size.width() <= room)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False


class ModuleBar(QToolBar):
    """Et klikk på en modul viser funksjonene og panelene i den. Funksjonene er de samme som i knappene ellers."""

    def __init__(self, modules: Iterable[Module], show_page: Callable[[QWidget], None]):
        super().__init__("Moduler")
        self.buttons: dict[str, QToolButton] = {}
        self.setObjectName("moduler")  # Navnet i oppsettet som huskes.
        self.setMovable(False)
        self._icons: dict[str, str] = {}
        self.functions: list[Function] = []
        """Hurtigtastene som åpner modulene."""
        for number, module in enumerate(modules, 1):
            button = QToolButton()
            button.setObjectName("modulebutton")
            button.setText(module.name)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setIconSize(QSize(22, 22))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setMenu(self._menu(module, show_page, button))
            for menu in (button.menu(), *(function.action.menu() for function in module.functions)):
                if menu:
                    menu.installEventFilter(self)
            button.menu().aboutToHide.connect(partial(button.setDown, False))
            self.addWidget(button)
            action = QAction(f"Åpne modulen {module.name}", self, triggered=partial(self._open, button))
            action.setToolTip(f"Funksjonene og panelene i {module.name}")
            action.setAutoRepeat(False)
            action.changed.connect(partial(self._show_tip, button, action))
            self.functions.append(Function(action, key=f"modul_{module.name.lower()}", default=f"Alt+{number}"))
            CornerKey(button, action)
            self.buttons[module.name] = button
            self._icons[module.name] = module.icon
            modes = [function.action for function in module.functions if function.mode]
            for action in modes:
                action.toggled.connect(partial(self._show_active, button, modes))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._keep_room()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._keep_room()

    def _keep_room(self) -> None:
        """Alle modulene skal alltid synes, så vinduet kan ikke bli lavere enn dem."""
        spacing = self.layout().spacing()
        height = sum(button.sizeHint().height() + spacing for button in self.buttons.values())
        self.setMinimumHeight(height + 8)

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

    def _open(self, button: QToolButton, _checked: bool = False) -> None:
        """Vis menyen fra tastaturet, med den første funksjonen som kan brukes, valgt. Er den åpen, lukkes den."""
        menu, was_open = button.menu(), button.menu().isVisible()
        self._close_menus()
        if was_open:
            return
        button.setDown(True)
        menu.popup(button.mapToGlobal(QPoint(button.width(), 0)))
        first = next((action for action in menu.actions() if action.isEnabled() and action.isVisible()), None)
        if first:
            menu.setActiveAction(first)

    def _close_menus(self) -> None:
        for button in self.buttons.values():
            button.menu().close()

    @staticmethod
    def _show_tip(button: QToolButton, action: QAction) -> None:
        button.setToolTip(action.toolTip())

    def eventFilter(self, watched, event) -> bool:
        """Hurtigtastene virker også mens en meny er åpen. Funksjonen starter, og menyen lukkes."""
        kinds = QEvent.Type
        if event.type() not in (kinds.ShortcutOverride, kinds.KeyPress):
            return False
        if event.key() == Qt.Key.Key_Alt:
            return True  # Ellers lukker Qt menyen før resten av tasten kommer, og den åpnes igjen.
        sequence = pressed(event)
        if not sequence or sequence in MENU_KEYS:
            return False
        found = [action for action in self.window().actions() if sequence in action.shortcuts()]
        if not found:
            return False
        if event.type() == kinds.ShortcutOverride:
            event.accept()  # Ellers kan den samme tasten både lukke menyen og åpne den igjen.
            return True
        # En tast som ikke kan brukes nå, gjør ingenting. Ellers leter Qt etter bokstaven i menyen.
        action = next((action for action in found if action.isEnabled()), None)
        if action and not event.isAutoRepeat():
            if all(action is not function.action for function in self.functions):
                self._close_menus()
            action.trigger()
        return True

    @staticmethod
    def _show_active(button: QToolButton, modes: list[QAction], _on: bool) -> None:
        """Framhev modulen mens et av verktøyene i den er på."""
        active = any(action.isChecked() for action in modes)
        if button.property("active") != active:
            button.setProperty("active", active)
            button.style().unpolish(button)
            button.style().polish(button)

    def set_theme(self, theme: Theme) -> None:
        for name, button in self.buttons.items():
            button.setIcon(icon(self._icons[name], theme, 22))
