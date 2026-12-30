"""Kartet, flybildene og 3D ligger på faste plasser, og kan bytte plass med hverandre.

Det er tre plasser: to over hverandre til venstre, og en til høyre. Plassene og størrelsene står
stille, og det er bare innholdet som flyttes.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QPoint, QRect, QSize, Qt
from qgis.PyQt.QtWidgets import QFrame, QMenu, QSplitter, QVBoxLayout, QWidget

from ..header import HEADER, Header
from ..theme import Theme, icon

ORDER = "ardig/visninger"
LEAST_HEADER = 150
HALF = 10000


class ViewHeader(Header):
    """Linjen øverst i en visning. Et drag bytter plass, og den kan ikke minimeres."""

    def __init__(self, box: ViewBox, views: Views):
        super().__init__(box, views)
        for part in (self.fold, self.summary):
            part.hide()
        self.layout().setContentsMargins(10, 0, 6, 0)
        self.layout().addStretch()
        for widget in (self.menu, self.close_button):
            self.layout().removeWidget(widget)
            self.layout().addWidget(widget)
        self.menu.setToolTip("Bytt plass")
        self.menu.setAccessibleName(f"Bytt plass: {box.name}")
        self.close_button.clicked.disconnect()
        if box.close_view:
            self.close_button.clicked.connect(lambda: box.close_view())
            self.close_button.setToolTip("Lukk")
            self.close_button.setAccessibleName(f"Lukk: {box.name}")
        else:
            self.close_button.hide()

    def sizeHint(self) -> QSize:
        return QSize(LEAST_HEADER, HEADER)


class ViewBox(QWidget):
    """En visning med overskriften over."""

    def __init__(self, key: str, name: str, content: QWidget, views: Views, close: Callable[[], None] | None):
        super().__init__()
        self.key, self.name, self.content, self.close_view = key, name, content, close
        self.header = ViewHeader(self, views)
        self.header.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(content, 1)

    @property
    def shown(self) -> bool:
        return not self.content.isHidden()

    def toggle(self) -> None:
        """Et klikk på overskriften gjør ingenting."""


class Views(QSplitter):
    """Visningene, i den rekkefølgen brukeren har lagt dem. Rekkefølgen huskes til neste gang."""

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setChildrenCollapsible(False)
        self.column = QSplitter(Qt.Orientation.Vertical)
        """De to plassene til venstre."""
        self.column.setChildrenCollapsible(False)
        self.boxes: dict[str, ViewBox] = {}
        self.order: list[str] = []
        """Hvilken visning som ligger øverst til venstre, nederst til venstre og til høyre."""
        self._default: list[str] = []
        self._shown: set[str] = set()
        self._target: QFrame | None = None

    def fill(self, *views: tuple[str, str, QWidget, Callable[[], None] | None]) -> None:
        """Legg inn de tre visningene, i rekkefølgen de har fra starten."""
        for key, name, content, close in views:
            self.boxes[key] = ViewBox(key, name, content, self, close)
        self._default = list(self.boxes)
        saved = _order(QgsSettings().value(ORDER, ""))
        self.order = saved if sorted(saved) == sorted(self._default) else list(self._default)
        self._place()
        self.update_views()

    def set_theme(self, theme: Theme) -> None:
        for box in self.boxes.values():
            box.header.menu.setIcon(icon("more", theme, 16))
            box.header.close_button.setIcon(icon("close", theme, 16))

    def box(self, key: str) -> ViewBox:
        return self.boxes[key]

    def swap(self, first: str, second: str) -> None:
        order = list(self.order)
        a, b = order.index(first), order.index(second)
        order[a], order[b] = order[b], order[a]
        self._arrange(order)

    def reset(self) -> None:
        self._arrange(list(self._default))

    def _arrange(self, order: list[str]) -> None:
        sizes = self.sizes(), self.column.sizes()
        shown = self._shown_slots()
        self.order = order
        QgsSettings().setValue(ORDER, json.dumps(order))
        self._place()
        self.update_views()
        # Plassene beholder størrelsen sin når de samme plassene er i bruk etterpå.
        if shown == self._shown_slots():
            self.setSizes(sizes[0])
            self.column.setSizes(sizes[1])

    def _place(self) -> None:
        first, second, third = (self.boxes[key] for key in self.order)
        self.column.insertWidget(0, first)
        self.column.insertWidget(1, second)
        self.insertWidget(0, self.column)
        self.insertWidget(1, third)
        for splitter in (self, self.column):
            for place in range(splitter.count()):
                splitter.setStretchFactor(place, 1)

    def _shown_slots(self) -> list[bool]:
        return [self.boxes[key].shown for key in self.order]

    def update_views(self) -> None:
        """Vis plassene som er i bruk, og del plassen med en visning som nettopp er slått på."""
        shown = {key for key, box in self.boxes.items() if box.shown}
        added, self._shown = shown - self._shown, shown
        left = [self.boxes[key] for key in self.order[:2]]
        right = self.boxes[self.order[2]]
        in_column = any(box.shown for box in left)
        column_opened = self.column.isHidden() and in_column
        right_opened = right.isHidden() and right.shown
        # Er det ingenting til høyre, står de to ved siden av hverandre og ikke over hverandre.
        wanted = Qt.Orientation.Vertical if right.shown else Qt.Orientation.Horizontal
        turned = self.column.orientation() != wanted
        self.column.setOrientation(wanted)
        for box in (*left, right):
            box.setVisible(box.shown)
            box.header.setVisible(len(shown) > 1)
        self.column.setVisible(in_column)
        if in_column and right.shown and (column_opened or right_opened):
            self.setSizes([self.width() // 2] * 2)
        if all(box.shown for box in left) and (turned or added & set(self.order[:2])):
            # Plassen er kanskje ikke regnet ut ennå, så be om to like store deler av mer enn den har.
            self.column.setSizes([HALF] * 2)

    # Menyen og flyttingen med musen. Header bruker disse på samme måte som for panelene.

    def move_menu(self, box: ViewBox) -> QMenu:
        menu = QMenu(self.window())
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for other in (self.boxes[key] for key in self.order):
            if other is not box and other.shown:
                menu.addAction(f"Bytt plass med {other.name}", lambda other=other: self.swap(box.key, other.key))
        menu.addSeparator()
        menu.addAction("Standardplassering", self.reset).setEnabled(self.order != self._default)
        return menu

    def drag(self, box: ViewBox, at: QPoint) -> tuple[str] | None:
        """Marker visningen ``box`` bytter plass med når den slippes her. ``at`` er et sted i vinduet."""
        window = self.window()
        if self._target is None:
            self._target = QFrame(window)
            self._target.setObjectName("droptarget")
            self._target.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        for other in self.boxes.values():
            rect = QRect(other.mapTo(window, QPoint(0, 0)), other.size())
            if other is not box and other.shown and rect.contains(at):
                self._target.setGeometry(rect)
                self._target.raise_()
                self._target.show()
                return (other.key,)
        self._target.hide()
        return None

    def drop(self, box: ViewBox, place: tuple[str]) -> None:
        self.swap(box.key, place[0])

    def end_drag(self) -> None:
        if self._target:
            self._target.hide()


def _order(text: str) -> list[str]:
    try:
        keys = json.loads(text)
    except (TypeError, ValueError):
        return []
    return [key for key in keys if isinstance(key, str)] if isinstance(keys, list) else []
