"""Når modusen der talltastene slår kartlag av og på, skal slutte av seg selv."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject, Qt, pyqtSignal
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QAbstractButton, QApplication, QMenu, QWidget

from ..keys import pressed

CLICKS = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


class LayerModeEnd(QObject):
    """Følger med på alt som trykkes mens modusen er på.

    ``other_used`` sendes før tasten eller klikket virker, så det virker som vanlig. Tallene 1 til 9,
    modusens egen tast, Esc (som har sin egen vei ut) og Ctrl, Shift og Alt alene avslutter ikke.
    """

    other_used = pyqtSignal()

    def __init__(self, own: QAction, parent: QObject):
        super().__init__(parent)
        self._own = own
        self._on = False

    def watch(self, on: bool) -> None:
        if on == self._on:
            return
        self._on = on
        app = QApplication.instance()
        app.installEventFilter(self) if on else app.removeEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        # ShortcutOverride kommer før hurtigtasten slås opp, så den er slått på igjen i tide.
        if kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            if self._ends_by_key(event):
                self.other_used.emit()
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            if isinstance(watched, QWidget) and event.button() in CLICKS and not self._is_own(watched, event):
                self.other_used.emit()
        return False

    def _ends_by_key(self, event) -> bool:
        sequence = pressed(event)
        if sequence is None or sequence == self._own.shortcut() or event.key() == Qt.Key.Key_Escape:
            return False
        held = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        number = Qt.Key.Key_1 <= event.key() <= Qt.Key.Key_9 and held == Qt.KeyboardModifier.NoModifier
        return not number

    def _is_own(self, widget: QWidget, event) -> bool:
        """Om klikket er på knappen eller menyvalget som selv slår modusen av."""
        if isinstance(widget, QMenu):
            return widget.actionAt(event.pos()) is self._own
        while widget is not None:
            if isinstance(widget, QAbstractButton):
                return getattr(widget, "defaultAction", lambda: None)() is self._own
            widget = widget.parentWidget()
        return False
