"""Hurtigtastene, dempet ved funksjonene de hører til.

Alle knapper med en funksjon fra ``Shortcuts`` får tasten sin av ``show_keys``. Tasten følger det brukeren velger.
"""

from __future__ import annotations

from collections.abc import Iterable

from qgis.PyQt.QtCore import QEvent, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolBar, QToolButton, QWidget

SIDE, TOP, UNDER = 8, 3, 15
"""Luft rundt ikonet når tasten står under det."""
RIGHT, GAP = 10, 2
"""Luft til høyre for tasten, og mellom den og teksten på knappen."""
LEFT, ROW_TOP, ROW_UNDER, BESIDE = 6, 3, 14, 4
"""Luft på knappene i verktøylinjene over kartet, der tasten står under navnet, og mellom ikonet og navnet."""


def key_text(action: QAction) -> str:
    """Tasten slik den heter på tastaturet."""
    return action.shortcut().toString(QKeySequence.SequenceFormat.NativeText).replace("Return", "Enter")


def pressed(event) -> QKeySequence | None:
    """Kombinasjonen som er trykket, eller None når det bare er en tast som Ctrl eller Shift."""
    key, modifiers = event.key(), Qt.KeyboardModifier
    if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Meta, 0, -1):
        return None
    if key == Qt.Key.Key_Backtab:  # Slik heter Shift+Tab i Qt.
        key = Qt.Key.Key_Tab
    held = [m for m in (modifiers.ControlModifier, modifiers.AltModifier, modifiers.MetaModifier) if event.modifiers() & m]
    # Shift er alt med i tegn som «!» og «?», men ikke i bokstaver og taster som F5.
    text = event.text()
    if event.modifiers() & modifiers.ShiftModifier and (held or not text.isprintable() or not text.strip() or text.isalpha()):
        held.append(modifiers.ShiftModifier)
    return QKeySequence(sum((_number(m) for m in held), key))


def _number(modifier) -> int:
    """Qt 6 har egne typer for tastene, Qt 5 bruker tall."""
    return modifier.value if hasattr(modifier, "value") else int(modifier)


def show_keys(window: QWidget, actions: Iterable[QAction]) -> dict[QToolButton, ButtonKey]:
    """Vis tasten på alle knappene i vinduet som har en av funksjonene.

    Vinduet må ta vare på svaret. Knappene er laget av Qt, og uten det slutter tastene å følge med.
    """
    known, keys = set(map(id, actions)), {}
    for button in window.findChildren(QToolButton):
        action = button.defaultAction()
        in_bar = isinstance(button.parentWidget(), QToolBar)
        if action and (id(action) in known or in_bar) and button.objectName() != "closefile":
            keys[button] = ButtonKey(button, action)
    return keys


class KeyLabel(QLabel):
    """Tasten til en funksjon. Den er tom når funksjonen ikke har noen."""

    def __init__(self, parent: QWidget, action: QAction):
        super().__init__(parent)
        self.setObjectName("key")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._action = action
        action.changed.connect(self._refresh)
        self.setText(key_text(action))

    def _refresh(self) -> None:
        # Signalet kommer også når funksjonen slås av og på.
        if key_text(self._action) != self.text():
            self.setText(key_text(self._action))
            self.fit()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self.fit()

    def fit(self) -> None:
        """Tilpass det rundt til bredden på tasten."""


class ButtonKey(KeyLabel):
    """Under navnet i verktøylinjene over kartet, og under ikonet når knappen er uten tekst. Ellers til høyre."""

    def __init__(self, button: QToolButton, action: QAction):
        super().__init__(button, action)
        self._style = ""
        button.installEventFilter(self)
        self.fit()
        self.show()

    def fit(self) -> None:
        button = self.parentWidget()
        if not isinstance(button, QToolButton):
            return
        width = self.sizeHint().width() if self.text() else 0
        if self._under_name():
            # Knappene får plass under navnet også uten tast, så navnene står på linje.
            right = max(RIGHT, width - button.fontMetrics().horizontalAdvance(button.text()))
            style = (
                f"QToolButton {{ padding: {ROW_TOP}px {right}px {ROW_UNDER}px {LEFT}px; }}"
                f" QToolButton:focus {{ padding: {ROW_TOP - 1}px {right - 1}px {ROW_UNDER - 1}px {LEFT - 1}px; }}"
            )
        elif button.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonIconOnly:
            right = RIGHT + (width + GAP if width else 0)
            style = f"QToolButton {{ padding-right: {right}px; }} QToolButton:focus {{ padding-right: {right - 1}px; }}"
        elif not width and button.parentWidget().objectName() == "mapbuttons":
            style = ""  # Disse står over hverandre, så ikonene trenger ikke å stå på samme linje.
        else:
            side = max(SIDE, (width + 4 - button.iconSize().width() + 1) // 2)
            style = (
                f"QToolButton {{ padding: {TOP}px {side}px {UNDER}px; }}"
                f" QToolButton:focus {{ padding: {TOP - 1}px {side - 1}px {UNDER - 1}px; }}"
            )
        if style != self._style:
            self._style = style
            button.setStyleSheet(style)
        self._place()

    def _under_name(self) -> bool:
        return self.parentWidget().parentWidget().objectName() == "toolrow"

    def _place(self) -> None:
        button, size = self.parentWidget(), self.sizeHint()
        if self._under_name():
            icon = 0 if button.icon().isNull() else button.iconSize().width() + BESIDE
            place = LEFT + icon, button.height() - size.height() - 1
        elif button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly:
            place = (button.width() - size.width()) // 2, button.height() - size.height() - 2
        else:
            place = button.width() - size.width() - RIGHT, (button.height() - size.height()) // 2
        self.setGeometry(*place, size.width(), size.height())

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False


class FieldKey(KeyLabel):
    """Til høyre i en bred knapp, eller i et tomt felt til brukeren står i det."""

    def __init__(self, field: QLineEdit | QPushButton, action: QAction):
        super().__init__(field, action)
        field.installEventFilter(self)
        if isinstance(field, QLineEdit):
            field.textChanged.connect(self.fit)
        self.fit()

    def fit(self, *_args) -> None:
        field, size = self.parentWidget(), self.sizeHint()
        if not isinstance(field, (QLineEdit, QPushButton)):  # Feltet mister fokus når vinduet slettes.
            return
        self.move(field.width() - size.width() - 9, (field.height() - size.height()) // 2)
        self.resize(size)
        self.setVisible(isinstance(field, QPushButton) or not field.text() and not field.hasFocus())

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.fit()
        return False


class KeyLine(QWidget):
    """Funksjoner som bare har en hurtigtast, på én linje: tasten og hva den gjør."""

    def __init__(self, *actions: tuple[QAction, str]):
        """Hver funksjon med det korte navnet den har her."""
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self._parts = []
        for action, short in actions:
            name = QLabel(short)
            name.setObjectName("muted")
            name.setToolTip(action.toolTip())
            part = LineKey(self, action), name
            self._parts.append(part)
            for label in part:
                row.addWidget(label)
            row.addSpacing(6)
        row.addStretch(1)
        self.fit()

    def fit(self) -> None:
        for key, name in self._parts:
            for label in (key, name):
                label.setVisible(bool(key.text()))
        self.setVisible(any(key.text() for key, _ in self._parts))


class LineKey(KeyLabel):
    def _refresh(self) -> None:
        super()._refresh()
        self.parentWidget().fit()
