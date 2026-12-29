"""Hurtigtaster som brukeren kan endre."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QEvent, QSize, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .theme import Theme, icon

SETTING = "ardig/hurtigtaster"
RESERVED = {"Esc": "avbryter en flytting"}
ALIASES = {"mellomrom": "space", "enter": "return", "delete": "del", "slett": "del", "control": "ctrl", "tabulator": "tab"}
"""Andre navn på tastene i et søk."""


@dataclass(frozen=True)
class Command:
    key: str
    """Navnet i innstillingene. Må ikke endres når teksten på knappen endres."""
    action: QAction
    default: str
    hint: str
    alternative: str = ""
    """En fast tast som også virker, så lenge brukeren ikke har valgt den til noe annet."""


class Shortcuts:
    """Funksjonene som kan få hurtigtast, og tastene de har nå.

    Bare det brukeren har endret lagres, så nye standardtaster når fram til alle andre.
    """

    def __init__(self):
        self.commands: dict[str, Command] = {}

    def add(self, key: str, action: QAction, default: str = "", alternative: str = "") -> None:
        if key in self.commands:
            raise ValueError(f"Funksjonen {key} finnes fra før")
        default = QKeySequence(default).toString(QKeySequence.SequenceFormat.PortableText)
        self.commands[key] = Command(key, action, default, action.toolTip(), alternative)
        if action.isCheckable():
            action.setAutoRepeat(False)

    def current(self) -> dict[str, str]:
        changed = _load()
        # En tast brukeren har valgt, går foran en standardtast som er lik.
        taken = {changed[key] for key in self.commands if changed.get(key)}
        return {
            key: changed.get(key, "" if command.default in taken else command.default)
            for key, command in self.commands.items()
        }

    def apply(self) -> None:
        chosen = self.current()
        for key, text in chosen.items():
            command, extra = self.commands[key], self.alternative(key, chosen)
            keys = [QKeySequence(part) for part in (text, extra) if part]
            command.action.setShortcuts(keys)
            shown = " eller ".join(part.toString(QKeySequence.SequenceFormat.NativeText) for part in keys)
            command.action.setToolTip(f"{command.hint} ({shown})" if shown else command.hint)

    def alternative(self, key: str, chosen: dict[str, str]) -> str:
        """Den faste tasten i tillegg, eller ingenting når ``chosen`` bruker den til noe."""
        extra = self.commands[key].alternative
        return "" if extra in chosen.values() else extra

    def save(self, chosen: dict[str, str]) -> None:
        # Valg for funksjoner som ikke er lastet nå, som fra en utvidelse, blir stående.
        changed = {key: text for key, text in _load().items() if key not in self.commands}
        changed |= {key: text for key, text in chosen.items() if text != self.commands[key].default}
        QgsSettings().setValue(SETTING, json.dumps(changed))
        self.apply()


class KeyEdit(QKeySequenceEdit):
    """Tar imot én kombinasjon. Feltet i Qt venter på flere trykk etter hverandre."""

    def keyPressEvent(self, event) -> None:
        if sequence := _pressed(event):
            self.setKeySequence(sequence)

    def keyReleaseEvent(self, event) -> None:
        pass


def _pressed(event) -> QKeySequence | None:
    """Kombinasjonen som er trykket, eller None når det bare er en tast som Ctrl eller Shift."""
    key, modifiers = event.key(), Qt.KeyboardModifier
    if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Meta, 0, -1):
        return None
    held = [m for m in (modifiers.ControlModifier, modifiers.AltModifier, modifiers.MetaModifier) if event.modifiers() & m]
    # Shift er alt med i tegn som «!» og «?», men ikke i bokstaver og taster som F5.
    text = event.text()
    if event.modifiers() & modifiers.ShiftModifier and (held or not text.isprintable() or not text.strip() or text.isalpha()):
        held.append(modifiers.ShiftModifier)
    return QKeySequence(sum((_number(m) for m in held), key))


class FindField(QLineEdit):
    """Søk etter navn eller tast. F-tastene og kombinasjoner med Ctrl kan trykkes i stedet for å skrives."""

    def __init__(self):
        super().__init__()
        self.setObjectName("find")
        self.setPlaceholderText("Søk etter funksjon eller tast")
        self.setAccessibleName("Søk etter funksjon eller tast")
        self.setClearButtonEnabled(True)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()  # Trykket er et søk, og skal ikke starte funksjonen.
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:
        keys, held = Qt.Key, event.modifiers()
        if event.key() == keys.Key_Escape and self.text():
            self.clear()
            return
        control = held & Qt.KeyboardModifier.ControlModifier and not held & Qt.KeyboardModifier.AltModifier  # AltGr
        editing = event.key() in (
            *(keys.Key_A, keys.Key_C, keys.Key_V, keys.Key_X, keys.Key_Y, keys.Key_Z),
            *(keys.Key_Left, keys.Key_Right, keys.Key_Home, keys.Key_End, keys.Key_Backspace, keys.Key_Delete, keys.Key_Insert),
        )
        if keys.Key_F1 <= event.key() <= keys.Key_F35 or control and not editing:
            if sequence := _pressed(event):
                self.setText(sequence.toString(QKeySequence.SequenceFormat.NativeText))
            return
        super().keyPressEvent(event)


def rank(query: str, name: str, key: str) -> int | None:
    """Hvor godt funksjonen svarer til søket: 0 er best, og None er ikke noe treff.

    ``key`` er tasten slik den står i innstillingene. Har søket ett tegn, må det være hele tasten
    eller begynnelsen på et ord i navnet, ellers treffer det nesten alt.
    """
    query, key = " ".join(query.lower().split()), key.lower()
    if not query:
        return 0
    pressed = re.sub(r"\bpage ?(up|down)\b", r"pg\1", query)
    wanted = "+".join(ALIASES.get(part, part) for part in re.sub(r"\s*\+\s*|\s+", "+", pressed).split("+"))
    if key and key == wanted:
        return 0
    if key and (wanted in key.split("+") or len(wanted) > 1 and key.startswith(wanted)):
        return 1
    words = re.findall(r"\w+", name.lower())
    if len(query) == 1:
        return 2 if any(word.startswith(query) for word in words) else None
    return 2 if all(any(part in word for word in words) for part in query.split()) else None


class ShortcutDialog(QDialog):
    def __init__(self, shortcuts: Shortcuts, theme: Theme, parent: QWidget | None = None):
        super().__init__(parent)
        self._shortcuts = shortcuts
        self.setWindowTitle("Hurtigtaster")
        self.setObjectName("shortcuts")
        self.edits: dict[str, QKeySequenceEdit] = {}
        self._also: dict[str, QLabel] = {}
        about = QLabel("Klikk i et felt og trykk tasten eller kombinasjonen du vil bruke.")
        about.setObjectName("muted")

        self.find = FindField()
        self.find.textChanged.connect(self._find)
        self._nothing = QLabel("Ingen funksjoner har dette navnet eller denne tasten.")
        self._nothing.setObjectName("muted")
        self._nothing.hide()

        rows = QWidget()
        self._layout = QVBoxLayout(rows)
        self._layout.setContentsMargins(0, 0, 8, 0)
        self._layout.setSpacing(6)
        self.rows: dict[str, QWidget] = {}
        current = shortcuts.current()
        for key, command in shortcuts.commands.items():
            name = command.action.text()
            row = self.rows[key] = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            edit = KeyEdit(QKeySequence(current[key]))
            edit.setFixedWidth(170)
            edit.findChild(QLineEdit).setPlaceholderText("Ingen")
            edit.setAccessibleName(f"Hurtigtast for {name}")
            edit.keySequenceChanged.connect(self._check)
            self.edits[key] = edit
            line.addWidget(QLabel(name), 1)
            if command.alternative:
                also = self._also[key] = QLabel(f"også {command.alternative}")
                also.setObjectName("muted")
                line.addWidget(also)
            line.addWidget(edit)
            for image, text, value in (
                ("close", f"Fjern hurtigtasten for {name}", ""),
                ("undo", f"Bruk standardtasten for {name}: {command.default or 'ingen'}", command.default),
            ):
                button = QToolButton()
                button.setIcon(icon(image, theme, 16))
                button.setIconSize(QSize(16, 16))
                button.setToolTip(text)
                button.setAccessibleName(text)
                button.clicked.connect(lambda _on=False, edit=edit, value=value: edit.setKeySequence(QKeySequence(value)))
                line.addWidget(button)
            self._layout.addWidget(row)
        self._layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidget(rows)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.problem = QLabel()
        self.problem.setObjectName("error")
        self.problem.setWordWrap(True)
        roles = QDialogButtonBox.ButtonRole
        buttons = QDialogButtonBox()
        self.save_button = buttons.addButton("Lagre", roles.AcceptRole)
        buttons.addButton("Avbryt", roles.RejectRole)
        self.reset_button = buttons.addButton("Bruk standard for alle", roles.ResetRole)
        self.reset_button.clicked.connect(self._reset)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for button in buttons.buttons():
            # Ellers lagrer Enter vinduet mens brukeren prøver å velge tasten.
            button.setAutoDefault(False)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(self.find)
        layout.addWidget(about)
        layout.addWidget(self._nothing)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)
        self.resize(rows.sizeHint().width() + 60, min(rows.sizeHint().height() + 150, 640))
        self._scroll = scroll
        self.find.setFocus()
        self._check()

    def _find(self, query: str) -> None:
        """Vis bare funksjonene som svarer til søket, med treff på tasten øverst."""
        chosen, found = self.chosen(), {}
        for key, command in self._shortcuts.commands.items():
            ranks = [rank(query, command.action.text(), part) for part in (chosen[key], self._shortcuts.alternative(key, chosen))]
            found[key] = min((value for value in ranks if value is not None), default=None)
        for place, key in enumerate(sorted(found, key=lambda key: 9 if found[key] is None else found[key])):
            self._layout.insertWidget(place, self.rows[key])
            self.rows[key].setVisible(found[key] is not None)
        self._nothing.setVisible(all(value is None for value in found.values()))
        self._scroll.verticalScrollBar().setValue(0)

    def chosen(self) -> dict[str, str]:
        form = QKeySequence.SequenceFormat.PortableText
        return {key: edit.keySequence().toString(form) for key, edit in self.edits.items()}

    def accept(self) -> None:
        if self._check():
            self._shortcuts.save(self.chosen())
            super().accept()

    def _reset(self) -> None:
        for key, edit in self.edits.items():
            edit.setKeySequence(QKeySequence(self._shortcuts.commands[key].default))

    def _check(self, _sequence: QKeySequence | None = None) -> bool:
        """Vis tastene som ikke kan brukes, og slå av «Lagre» så lenge det er noen."""
        users: dict[str, list[str]] = {}
        chosen = self.chosen()
        for key, also in self._also.items():
            also.setVisible(bool(self._shortcuts.alternative(key, chosen)))
        for key, text in chosen.items():
            if text:
                users.setdefault(text, []).append(self._shortcuts.commands[key].action.text())
        problems = [f"{text} kan ikke velges, for den {RESERVED[text]}." for text in users if text in RESERVED]
        problems += [f"{text} er valgt for både {' og '.join(names)}." for text, names in users.items() if len(names) > 1]
        self.problem.setText("\n".join(problems))
        self.problem.setVisible(bool(problems))
        self.save_button.setEnabled(not problems)
        return not problems


def _number(modifier) -> int:
    """Qt 6 har egne typer for tastene, Qt 5 bruker tall."""
    return modifier.value if hasattr(modifier, "value") else int(modifier)


def _load() -> dict[str, str]:
    try:
        saved = json.loads(QgsSettings().value(SETTING, "{}"))
    except (TypeError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    return {key: text for key, text in saved.items() if isinstance(text, str)}
