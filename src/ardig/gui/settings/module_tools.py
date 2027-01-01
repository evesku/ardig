"""Verktøylinjene over kartet, en for hver modul som er åpen."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import replace
from functools import partial

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QEvent, QPoint, QRect, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QFrame, QLabel, QLayout, QMenu, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from ..keys import ROW_UNDER, ButtonKey
from ..module import Module, Page
from ..theme import Theme, icon
from .docks import Panel, Panels

OPEN = "ardig/apne_moduler"
GAP = 2


class FlowLayout(QLayout):
    """Knappene etter hverandre, på så mange linjer som bredden krever."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._items = []

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        margins = self.contentsMargins()
        inside = QRect(0, 0, width - margins.left() - margins.right(), 0)
        return self._arrange(inside, move=False) + margins.top() + margins.bottom()

    def setGeometry(self, area: QRect) -> None:
        super().setGeometry(area)
        self._arrange(area.marginsRemoved(self.contentsMargins()), move=True)

    def sizeHint(self) -> QSize:
        margins = self.contentsMargins()
        width = sum(item.sizeHint().width() + GAP for item in self._items)
        return QSize(width, self._line).grownBy(margins)

    @property
    def _line(self) -> int:
        return max((item.sizeHint().height() for item in self._items), default=0)

    def minimumSize(self) -> QSize:
        """Linjen skal ikke tvinge panelene til å bli smalere."""
        return QSize(0, self.sizeHint().height())

    def _arrange(self, area: QRect, move: bool) -> int:
        """Svaret er høyden knappene trenger."""
        x, y, height = area.x(), area.y(), self._line
        for place, item in enumerate(self._items):
            if item.isEmpty():
                continue  # skjulte knapper tar ikke plass
            width = item.sizeHint().width()
            heading = item.widget().objectName() == "rowgroup"  # hver del begynner på en ny linje
            needed = width
            partner = item.widget().property("partner")  # den motsatte funksjonen skal stå på samme linje
            if partner and not partner.isHidden():
                needed += GAP + next(o.sizeHint().width() for o in self._items[place:] if o.widget() is partner)
            if x > area.x() and (heading or x + needed > area.x() + area.width()):
                x, y = area.x(), y + height + GAP
            if move:
                item.setGeometry(QRect(QPoint(x, y), QSize(width, height)))
            x += width + GAP
        return y + height - area.y()


class PanelButton(QToolButton):
    """Viser og skjuler et panel. Den er fylt mens panelet er framme."""

    def __init__(self, page: Page, mark: str, panels: Panels):
        super().__init__()
        self.setObjectName("panelbutton")
        self.setText(f"Panelet {page.name}")
        self.setToolTip(f"Vis eller skjul panelet {page.name}")
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(18, 18))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCheckable(True)
        self.mark, self._panels = mark, panels
        self._panel: Panel = panels.of(page.content)
        self._panel.installEventFilter(self)
        self.clicked.connect(self._press)
        self.setChecked(not self._panel.isHidden())

    def set_theme(self, theme: Theme) -> None:
        # Ikonet får fargen til teksten, både på fylt og tom bunn.
        self.setIcon(icon(self.mark, replace(theme, accent=theme.panel), 18))

    def _press(self) -> None:
        panel = self._panel
        # Ligger panelet bak en annen fane eller er minimert, hentes det fram i stedet for å skjules.
        if not panel.isHidden() and not panel.minimised and not panel.visibleRegion().isEmpty():
            panel.hide()
        else:
            self._panels.show(panel)
        self.setChecked(not panel.isHidden())

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.ShowToParent, QEvent.Type.HideToParent):
            self.setChecked(not self._panel.isHidden())
        return False


class ToolRow(QWidget):
    """Funksjonene i en modul, med hurtigtastene."""

    def __init__(self, module: Module, panels: Panels):
        super().__init__()
        self.setObjectName("toolrow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        flow = FlowLayout(self)
        flow.setContentsMargins(10, 3, 6, 4)
        name = QLabel(module.name)
        name.setObjectName("rowname")
        name.setContentsMargins(0, 0, 0, ROW_UNDER - 3)  # På linje med navnene på knappene.
        flow.addWidget(name)
        self.panel_buttons = [PanelButton(page, module.icon, panels) for page in module.pages]
        for button in self.panel_buttons:
            flow.addWidget(button)
        self.buttons: list[QToolButton] = []
        self._keys = []  # Uten dette slutter tastene å følge med.
        options = {action for function in module.functions for action in function.options}
        self._groups: list[tuple[QLabel, list[QAction]]] = []
        self._separators: list[tuple[QFrame, list[QAction], list[QAction]]] = []
        """Streken, knappene foran den og knappene i paret eller rekken etter."""
        segment: list[QAction] = []
        before: list[QAction] = []
        previous: tuple[str, str] | None = None
        pairs = {function.action: (function.group, function.pair) for function in module.functions if function.pair}
        for function in module.functions:
            if not function.listed or function.action in options:
                continue
            if function.group and (not self._groups or self._groups[-1][0].text() != function.group):
                heading = QLabel(function.group)
                heading.setObjectName("rowgroup")
                heading.setContentsMargins(0, 0, 0, ROW_UNDER - 3)
                flow.addWidget(heading)
                self._groups.append((heading, []))
            if previous and previous[0] == function.group and previous[1] != function.pair:
                before, segment = before + segment, []
                separator = QFrame()
                separator.setObjectName("pairline")
                separator.setFixedWidth(1)
                flow.addWidget(separator)
                self._separators.append((separator, before, segment))
            elif not previous or previous[0] != function.group:
                before, segment = [], []
            previous = function.group, function.pair
            segment.append(function.action)
            function.action.changed.connect(self._follow_separators)
            button = QToolButton()
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIconSize(QSize(18, 18))
            # Ellers tar knappen tastene fra kartet etter et klikk.
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setDefaultAction(function.action)
            if function.action.menu():
                button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            elif function.options:
                # Et klikk på knappen velger funksjonen, og pilen viser valgene.
                menu = QMenu(button)
                menu.addActions(function.options)
                button.setMenu(menu)
                button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            flow.addWidget(button)
            self.buttons.append(button)
            self._keys.append(ButtonKey(button, function.action))
            if function.group:
                self._groups[-1][1].append(function.action)
                function.action.changed.connect(partial(self._follow, button, function.action))
                self._follow(button, function.action)
        for first, second in zip(self.buttons, self.buttons[1:]):
            pair = pairs.get(first.defaultAction())
            if pair and pair == pairs.get(second.defaultAction()):
                first.setProperty("partner", second)
        self._follow_separators()

    def _follow_separators(self) -> None:
        for separator, before, after in self._separators:
            separator.setVisible(any(a.isVisible() for a in before) and any(a.isVisible() for a in after))

    def _follow(self, button: QToolButton, action: QAction) -> None:
        """En knapp som ikke gjelder filen skjules, og overskriften når ingen under den gjelder."""
        button.setVisible(action.isVisible())
        for heading, actions in self._groups:
            if action in actions:
                heading.setVisible(any(other.isVisible() for other in actions))


class ModuleTools(QScrollArea):
    """Modulene som er åpne huskes til neste gang ARDig starter.

    Linjene får høyst halve høyden, så kartet alltid synes. Trenger de mer, kan de rulles.
    """

    changed = pyqtSignal(str, bool)
    """Modulen er åpnet eller lukket."""

    def __init__(self, modules: Iterable[Module], panels: Panels):
        super().__init__()
        self._panels = panels
        self._theme: Theme | None = None
        self._area: QWidget | None = None
        self._height = 0
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._modules = {module.name: module for module in modules}
        self.rows: dict[str, ToolRow] = {}
        """Linjene som er laget. En linje lages første gang modulen åpnes."""
        self.setObjectName("moduletools")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWidgetResizable(True)
        self._content = QWidget()
        self._content.setObjectName("moduletoolrows")
        self.setWidget(self._content)
        self._content.installEventFilter(self)
        self._layout = QVBoxLayout(self._content)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self.hide()

    def follow(self, area: QWidget) -> None:
        """Hold linjene under halve høyden av denne."""
        self._area = area
        area.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        kinds = QEvent.Type
        if event.type() == (kinds.LayoutRequest if watched is self._content else kinds.Resize):
            self._fit()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def sizeHint(self) -> QSize:
        return QSize(0, self._height)

    def minimumSizeHint(self) -> QSize:
        """Vinduet kan gjøres lavere selv om mange moduler er åpne, men ingen knapp skal bli klippet."""
        buttons = [button for name in self.opened for button in (*self.rows[name].buttons, *self.rows[name].panel_buttons)]
        if not buttons:
            return QSize(0, 0)
        margins = self.rows[self.opened[0]].layout().contentsMargins()
        widest = max(button.sizeHint().width() for button in buttons)
        return QSize(widest + margins.left() + margins.right() + self.verticalScrollBar().sizeHint().width(), 0)

    def _fit(self) -> None:
        if not self._area:
            return
        needed = self._content.heightForWidth(self._area.width()) if self.opened else 0
        height = min(needed, self._area.height() // 2)
        if height != self._height:
            self._height = height
        self.updateGeometry()

    @property
    def opened(self) -> list[str]:
        return [name for name in self._modules if name in self.rows and not self.rows[name].isHidden()]

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        for row in self.rows.values():
            for button in row.panel_buttons:
                button.set_theme(theme)

    def restore(self) -> None:
        """Åpne modulene som var åpne sist."""
        try:
            names = json.loads(QgsSettings().value(OPEN, "[]"))
        except (TypeError, ValueError):
            return
        for name in names if isinstance(names, list) else []:
            if name in self._modules:
                self._show(name, True)

    def toggle(self, name: str) -> None:
        self._show(name, name not in self.opened)
        QgsSettings().setValue(OPEN, json.dumps(self.opened))

    def _show(self, name: str, on: bool) -> None:
        if on and name not in self.rows:
            order = list(self._modules)
            place = sum(order.index(other) < order.index(name) for other in self.rows)
            self.rows[name] = ToolRow(self._modules[name], self._panels)
            for button in self.rows[name].panel_buttons:
                button.set_theme(self._theme)
            self._layout.insertWidget(place, self.rows[name])
        self.rows[name].setVisible(on)
        self.setVisible(bool(self.opened))
        self._fit()
        self.changed.emit(name, on)
