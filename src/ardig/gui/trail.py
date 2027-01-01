"""Sporet i loggen: hva brukeren gjorde og hva ARDig svarte, så en feil kan gjenskapes."""

from __future__ import annotations

import re
import time
from functools import partial

from qgis.core import Qgis, QgsApplication, QgsNetworkAccessManager, QgsNetworkReplyContent
from qgis.PyQt.QtCore import QEvent, QObject, Qt
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtNetwork import QNetworkReply

from .journal import write

REPEATS = 3
"""Så mange ganger skrives den samme meldingen fra QGIS, eller den samme nettfeilen."""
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
        self._repeated: dict[str, int] = {}
        self._layers: tuple[str, ...] = ()
        self._started = 0.0
        self._canvas = window.canvas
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
        canvas.layersChanged.connect(self._layers_changed)
        canvas.renderStarting.connect(self._drawing)
        canvas.mapCanvasRefreshed.connect(self._drawn)
        canvas.renderErrorOccurred.connect(lambda error, layer: write(f"Feil under tegning av {layer.name()}: {error}"))
        QgsNetworkAccessManager.instance().finished[QgsNetworkReplyContent].connect(self._fetched)
        QgsApplication.messageLog().messageReceived[str, str, Qgis.MessageLevel].connect(self._logged)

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
            if curves := workspace.curves:
                more = " …" if len(curves) > SHOWN else ""
                write(f"Valgt grense {', '.join(map(str, curves[:SHOWN]))}{more}")
        elif chosen := workspace.chosen:
            more = " …" if len(chosen) > SHOWN else ""
            write(f"Valgt {len(chosen)} flater eller punkter, gruppe {', '.join(map(str, chosen[:SHOWN]))}{more}")

    def _edited(self, before) -> None:
        if session := self._workspace.session:
            write(f"Filen er endret, {len(before.groups)} grupper før og {len(session.document.groups)} nå")

    def _layers_changed(self) -> None:
        layers = []
        for layer in self._canvas.layers():
            source = "" if layer.providerType() == "memory" else f" {layer.source()[:300]}"
            layers.append(f"{layer.name()} [{layer.providerType()}]{source}")
        if tuple(layers) != self._layers:
            self._layers = tuple(layers)
            write("Lag i kartet, øverst først:" + "".join(f"\n    {layer}" for layer in layers))

    def _drawing(self) -> None:
        self._started = time.monotonic()
        write(f"Tegner kartet, 1:{self._canvas.scale():.0f}, {len(self._canvas.layers())} lag")

    def _drawn(self) -> None:
        write(f"Kartet er tegnet, {(time.monotonic() - self._started) * 1000:.0f} ms")

    def _fetched(self, reply: QgsNetworkReplyContent) -> None:
        # Qt avbryter henting selv når kartet flyttes.
        errors = QNetworkReply.NetworkError
        if reply.error() in (errors.NoError, errors.OperationCanceledError):
            return
        url = reply.request().url()
        self._once(f"nett {url.host()} {reply.error()}", f"Nettfeil: {reply.errorString()} {url.toString()}")

    def _logged(self, text: str, tag: str, level) -> None:
        names = {Qgis.MessageLevel.Warning: "advarsel", Qgis.MessageLevel.Critical: "feil"}
        # Adressen til hver kartrute er forskjellig.
        kind = f"{tag} {re.sub(r'[0-9]+', '', text)[:80]}"
        self._once(kind, f"QGIS {names.get(level, 'melding')}, {tag}: {text}")

    def _once(self, kind: str, text: str) -> None:
        """Skriv teksten, men ikke mer enn noen få av samme slag."""
        count = self._repeated[kind] = self._repeated.get(kind, 0) + 1
        if count <= REPEATS:
            write(text[:1000] + (" [flere av disse skrives ikke]" if count == REPEATS else ""))

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick):
            place = event.pos()
            name = BUTTONS.get(event.button(), "en annen")
            write(f"Trykket {name} museknapp i kartet, {place.x()}, {place.y()}")
        return False
