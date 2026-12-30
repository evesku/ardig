"""Sporet i loggen: hva brukeren gjorde og hva ARDig svarte, så en feil kan gjenskapes."""

from __future__ import annotations

import re
from functools import partial

from qgis.core import Qgis, QgsApplication
from qgis.PyQt.QtCore import QEvent, QObject, Qt
from qgis.PyQt.QtGui import QAction

from .journal import write

REPEATS = 3
"""Så mange ganger skrives den samme advarselen fra QGIS."""
BUTTONS = {
    Qt.MouseButton.LeftButton: "venstre",
    Qt.MouseButton.RightButton: "høyre",
    Qt.MouseButton.MiddleButton: "midtre",
}
SHOWN = 5
"""Så mange av gruppene som er valgt, skrives med nummer."""


class Trail(QObject):
    """Følger vinduet så lenge det finnes."""

    def __init__(self, window):
        super().__init__(window)
        self._workspace = window.workspace
        self._said = ""
        self._warnings: dict[str, int] = {}
        actions = [function.action for function in window.functions]
        actions += [command.action for command in window.settings.shortcuts.commands.values()]
        for action in {id(action): action for action in actions}.values():
            action.triggered.connect(partial(self._chosen, action))
        workspace, canvas = window.workspace, window.canvas
        workspace.message.connect(self._message)
        workspace.chosen_changed.connect(self._selected)
        workspace.curve_changed.connect(lambda: self._selected(curve=True))
        workspace.edited.connect(self._edited)
        canvas.mapToolSet.connect(lambda tool, _old=None: write(f"Verktøy: {type(tool).__name__}"))
        canvas.viewport().installEventFilter(self)
        QgsApplication.messageLog().messageReceived[str, str, Qgis.MessageLevel].connect(self._warning)

    @staticmethod
    def _chosen(action: QAction, checked: bool = False) -> None:
        state = (" (på)" if checked else " (av)") if action.isCheckable() else ""
        write(f"Valgte: {action.text()}{state}")

    def _message(self, text: str) -> None:
        # Mens noe dras, kommer den samme teksten med et nytt areal hele tiden.
        if (said := re.sub(r"\d+", "", text)) != self._said:
            self._said = said
            if text:
                write(f"Melding: {text}")

    def _selected(self, curve: bool = False) -> None:
        workspace = self._workspace
        if curve:
            if workspace.curve is not None:
                write(f"Valgt grense {workspace.curve}")
        elif chosen := workspace.chosen:
            more = " …" if len(chosen) > SHOWN else ""
            write(f"Valgt {len(chosen)} flater eller punkter, gruppe {', '.join(map(str, chosen[:SHOWN]))}{more}")

    def _edited(self, before) -> None:
        if session := self._workspace.session:
            write(f"Filen er endret, {len(before.groups)} grupper før og {len(session.document.groups)} nå")

    def _warning(self, text: str, tag: str, level) -> None:
        if level not in (Qgis.MessageLevel.Warning, Qgis.MessageLevel.Critical):
            return
        # Adressen til hver kartrute er forskjellig.
        kind = f"{tag} {re.sub(r'[0-9]+', '', text)[:80]}"
        count = self._warnings[kind] = self._warnings.get(kind, 0) + 1
        if count <= REPEATS:
            write(f"QGIS, {tag}: {text[:1000]}" + (" [flere av disse skrives ikke]" if count == REPEATS else ""))

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            place = event.pos()
            name = BUTTONS.get(event.button(), "en annen")
            write(f"Trykket {name} museknapp i kartet, {place.x()}, {place.y()}")
        return False
