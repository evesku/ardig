"""Hurtigtaster som brukeren kan endre."""

from __future__ import annotations

import json
from dataclasses import dataclass

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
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


@dataclass(frozen=True)
class Command:
    key: str
    """Navnet i innstillingene. Må ikke endres når teksten på knappen endres."""
    action: QAction
    default: str
    hint: str


class Shortcuts:
    """Funksjonene som kan få hurtigtast, og tastene de har nå.

    Bare det brukeren har endret lagres, så nye standardtaster når fram til alle andre.
    """

    def __init__(self):
        self.commands: dict[str, Command] = {}

    def add(self, key: str, action: QAction, default: str = "") -> None:
        if key in self.commands:
            raise ValueError(f"Funksjonen {key} finnes fra før")
        default = QKeySequence(default).toString(QKeySequence.SequenceFormat.PortableText)
        self.commands[key] = Command(key, action, default, action.toolTip())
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
        for key, text in self.current().items():
            command, sequence = self.commands[key], QKeySequence(text)
            command.action.setShortcut(sequence)
            shown = sequence.toString(QKeySequence.SequenceFormat.NativeText)
            command.action.setToolTip(f"{command.hint} ({shown})" if shown else command.hint)

    def save(self, chosen: dict[str, str]) -> None:
        # Valg for funksjoner som ikke er lastet nå, som fra en utvidelse, blir stående.
        changed = {key: text for key, text in _load().items() if key not in self.commands}
        changed |= {key: text for key, text in chosen.items() if text != self.commands[key].default}
        QgsSettings().setValue(SETTING, json.dumps(changed))
        self.apply()


class KeyEdit(QKeySequenceEdit):
    """Tar imot én kombinasjon. Feltet i Qt venter på flere trykk etter hverandre."""

    def keyPressEvent(self, event) -> None:
        key, modifiers = event.key(), Qt.KeyboardModifier
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Meta, 0, -1):
            return
        held = [m for m in (modifiers.ControlModifier, modifiers.AltModifier, modifiers.MetaModifier) if event.modifiers() & m]
        # Shift er alt med i tegn som «!» og «?», men ikke i bokstaver og taster som F5.
        text = event.text()
        if event.modifiers() & modifiers.ShiftModifier and (held or not text.isprintable() or not text.strip() or text.isalpha()):
            held.append(modifiers.ShiftModifier)
        self.setKeySequence(QKeySequence(sum((_number(m) for m in held), key)))

    def keyReleaseEvent(self, event) -> None:
        pass


class ShortcutDialog(QDialog):
    def __init__(self, shortcuts: Shortcuts, theme: Theme, parent: QWidget | None = None):
        super().__init__(parent)
        self._shortcuts = shortcuts
        self.setWindowTitle("Hurtigtaster")
        self.setObjectName("shortcuts")
        self.edits: dict[str, QKeySequenceEdit] = {}
        about = QLabel("Klikk i et felt og trykk tasten eller kombinasjonen du vil bruke.")
        about.setObjectName("muted")

        rows = QWidget()
        grid = QGridLayout(rows)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setColumnStretch(0, 1)
        current = shortcuts.current()
        for row, (key, command) in enumerate(shortcuts.commands.items()):
            name = command.action.text()
            edit = KeyEdit(QKeySequence(current[key]))
            edit.setMinimumWidth(170)
            edit.findChild(QLineEdit).setPlaceholderText("Ingen")
            edit.setAccessibleName(f"Hurtigtast for {name}")
            edit.keySequenceChanged.connect(self._check)
            self.edits[key] = edit
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(edit, row, 1)
            for column, image, text, value in (
                (2, "close", f"Fjern hurtigtasten for {name}", ""),
                (3, "undo", f"Bruk standardtasten for {name}: {command.default or 'ingen'}", command.default),
            ):
                button = QToolButton()
                button.setIcon(icon(image, theme, 16))
                button.setIconSize(QSize(16, 16))
                button.setToolTip(text)
                button.setAccessibleName(text)
                button.clicked.connect(lambda _on=False, edit=edit, value=value: edit.setKeySequence(QKeySequence(value)))
                grid.addWidget(button, row, column)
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
        layout.addWidget(about)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.problem)
        layout.addWidget(buttons)
        self.resize(460, min(rows.sizeHint().height() + 150, 640))
        self._check()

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
        for key, text in self.chosen().items():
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
