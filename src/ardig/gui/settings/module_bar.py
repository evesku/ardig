"""Raden til venstre, med en knapp for hver modul i ARDig."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import partial

from qgis.PyQt.QtCore import QEvent, QPoint, QSize, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import QMenu, QSizePolicy, QToolBar, QToolButton, QWidget

from ..keys import KeyLabel, pressed
from ..module import Function, Module
from ..theme import Theme, icon
from .module_tools import ModuleTools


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


class SideKey(KeyLabel):
    """Tasten til en knapp nederst i raden, til høyre for navnet."""

    def __init__(self, button: QToolButton, action: QAction):
        super().__init__(button, action)
        button.installEventFilter(self)
        self.fit()

    def fit(self) -> None:
        button, size = self.parentWidget(), self.sizeHint()
        if not isinstance(button, QToolButton):
            return
        room = (button.width() - button.fontMetrics().horizontalAdvance(button.text())) // 2 - 2
        self.setGeometry(button.width() - size.width() - 4, (button.height() - size.height()) // 2, size.width(), size.height())
        self.setVisible(bool(self.text()) and size.width() <= room)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.fit()
        return False


class ModuleBar(QToolBar):
    """Et klikk på en modul åpner eller lukker verktøylinjen dens over kartet. Et høyreklikk viser det samme som en meny."""

    def __init__(
        self,
        modules: Iterable[Module],
        show_page: Callable[[QWidget], None],
        tools: ModuleTools,
        bottom: Iterable[Function] = (),
        keyed: QAction | None = None,
    ):
        """``keyed`` er funksjonen nederst som også viser tasten sin."""
        super().__init__("Moduler")
        self._tools = tools
        self.menus: dict[str, QMenu] = {}
        self.buttons: dict[str, QToolButton] = {}
        self.setObjectName("moduler")  # Navnet i oppsettet som huskes.
        self.setMovable(False)
        self._icons: dict[str, str] = {}
        self.functions: list[Function] = []
        """Hurtigtastene som åpner og lukker modulene."""
        for number, module in enumerate(modules, 1):
            button = self._button(module.name)
            button.setCheckable(True)
            button.clicked.connect(partial(self._toggle, module.name))
            self.menus[module.name] = self._menu(module, show_page, button)
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(partial(self._open_menu, module.name))
            for menu in (self.menus[module.name], *(function.action.menu() for function in module.functions)):
                if menu:
                    menu.installEventFilter(self)
            self.addWidget(button)
            action = QAction(f"Åpne eller lukk modulen {module.name}", self, triggered=partial(self._toggle, module.name))
            action.setToolTip(f"Vis eller skjul funksjonene i {module.name} over kartet")
            action.setAutoRepeat(False)
            action.changed.connect(partial(self._show_tip, button, action))
            self.functions.append(Function(action, key=f"modul_{module.name.lower()}", default=str(number)))
            CornerKey(button, action)
            self.buttons[module.name] = button
            self._icons[module.name] = module.icon
            modes = [function.action for function in module.functions if function.mode]
            for action in modes:
                action.toggled.connect(partial(self._show_active, button, modes))
        tools.changed.connect(lambda name, on: self.buttons[name].setChecked(on))
        self._add_bottom(bottom, keyed)

    def _add_bottom(self, functions: Iterable[Function], keyed: QAction | None) -> None:
        """Knapper nederst i raden, som gjør noe med en gang i stedet for å åpne en modul.

        De har bare navnet, så raden fortsatt får plass på en lav skjerm. Tasten står i forklaringen,
        og ved siden av navnet på ``keyed``.
        """
        space = QWidget()
        space.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.addWidget(space)
        self.bottom: dict[str, QToolButton] = {}
        for function in functions:
            action = function.action
            button = self._button(action.text())
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setProperty("bottom", True)
            button.clicked.connect(partial(self._run, action))
            button.setToolTip(action.toolTip())
            action.changed.connect(partial(self._show_tip, button, action))
            self.bottom[action.text()] = button
            if action is keyed:
                SideKey(button, action)
            self.addWidget(button)

    def _run(self, action: QAction, _checked: bool = False) -> None:
        self._close_menus()
        action.trigger()

    @staticmethod
    def _button(text: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("modulebutton")
        button.setText(text)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        button.setIconSize(QSize(22, 22))
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def refresh(self, layer_keys: bool) -> None:
        """La tastene være i fred mens talltastene slår kartlag av og på."""
        for function in self.functions:
            function.action.setEnabled(not layer_keys)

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
        buttons = (*self.buttons.values(), *self.bottom.values())
        height = sum(button.sizeHint().height() + spacing for button in buttons)
        self.setMinimumHeight(height + 8)

    def _menu(self, module: Module, show_page: Callable[[QWidget], None], parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.setToolTipsVisible(True)
        group = ""
        for function in module.functions:
            if function.listed:
                if function.group != group:
                    group = function.group
                    menu.addSeparator()
                    menu.addAction(group).setEnabled(False)
                menu.addAction(function.action)
        if module.pages:
            menu.addSeparator()
            menu.addAction("Paneler").setEnabled(False)
        for page in module.pages:
            menu.addAction(page.name, partial(show_page, page.content))
        return menu

    def _toggle(self, name: str, _checked: bool = False) -> None:
        self._close_menus()
        self._tools.toggle(name)

    def _open_menu(self, name: str, _place: QPoint) -> None:
        button = self.buttons[name]
        self.menus[name].popup(button.mapToGlobal(QPoint(button.width(), 0)))

    def _close_menus(self) -> None:
        for menu in self.menus.values():
            menu.close()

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
