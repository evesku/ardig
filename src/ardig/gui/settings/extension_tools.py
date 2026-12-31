"""Menyen med verktøy fra pluginer, og det som skjer når et av dem velges."""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import partial
from pathlib import Path

from qgis.core import QgsSettings
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QObject, pyqtSignal
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QMenu

from ...evaluation import FAILURES
from ...extensions import ExtensionError, Registry, core_registry
from ...session import Session
from ..common import reason
from ..view.layers import DocumentLayers
from .pick_tool import PickTool
from .shortcuts import Shortcuts
from .tool_form import ToolForm, capital
from ..vertices import VertexFinder

SETTING = "ardig/utvidelser"


class ExtensionTools(QObject):
    opening = pyqtSignal()
    """Et verktøy er valgt, og andre må slippe kartet."""
    opened = pyqtSignal(bool)
    """Om skjemaet skal vises."""
    changed = pyqtSignal(object)
    """Dokumentet før et verktøy endret noe."""
    message = pyqtSignal(str)
    left = pyqtSignal()
    """Brukeren er ferdig med verktøyet."""
    add_requested = pyqtSignal()

    def __init__(self, canvas: QgsMapCanvas, registry: Registry, shortcuts: Shortcuts, parent):
        super().__init__(parent)
        self._canvas, self._registry, self._shortcuts = canvas, registry, shortcuts
        self._core = core_registry().tools.keys()
        self.actions: dict[str, QAction] = {}
        self._loaded: set[str] = set()
        self._blocked = False
        self.menu = QMenu(parent)
        self.menu.setToolTipsVisible(True)
        self.form = ToolForm()
        self.form.run.connect(self._run)
        self.form.closed.connect(self.left)
        self._session: Session | None = None
        self._pick: PickTool | None = None
        self.refresh()

    # Pluginene

    def load(self, files: Iterable[Path] = ()) -> list[str]:
        """Last filene brukeren har lagt til før, og de i ``files``. Svaret er feilene."""
        errors = []
        for file in dict.fromkeys([*saved_files(), *(str(Path(file).resolve()) for file in files)]):
            try:
                self._install(file)
            except ExtensionError as error:
                errors.append(str(error))
        self.refresh()
        return errors

    def add(self, file: Path) -> None:
        """Last en ny fil, og husk den til neste gang. Gir ExtensionError når den ikke kan brukes."""
        file = str(Path(file).resolve())
        if file not in self._loaded or file in saved_files():
            self._install(file)
        _save([*(old for old in saved_files() if old != file), file])
        self.refresh()

    def _install(self, file: str) -> None:
        self._registry.install_file(file)
        self._loaded.add(file)

    def remove(self, file: str) -> None:
        _save([old for old in saved_files() if old != file])
        self.refresh()
        self.message.emit(f"{Path(file).name} blir ikke lastet neste gang ARDig starter")

    def refresh(self) -> None:
        """Bygg menyen på nytt."""
        self.menu.clear()
        for name, tool in self._registry.tools.items():
            if name in self._core:
                continue
            if name not in self.actions:
                action = self.actions[name] = QAction(capital(tool.help), self.parent())
                action.triggered.connect(partial(self._open, name))
                # Uten dette virker ikke hurtigtasten før menyen er åpnet.
                self.parent().addAction(action)
                self._shortcuts.add(f"utvidelse/{name}", action)
            self.menu.addAction(self.actions[name])
        if not self.actions:
            self.menu.addAction("Ingen verktøy er lagt til").setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction("Legg til plugin …", self.add_requested.emit)
        for file in saved_files():
            self.menu.addAction(f"Fjern {Path(file).name}", partial(self.remove, file)).setToolTip(file)
        self._shortcuts.apply()
        self._enable()

    # Dokumentet

    def open_document(self, session: Session, finder: VertexFinder, layers: DocumentLayers) -> None:
        self._session = session
        self._pick = PickTool(self._canvas, session, finder, layers)
        self._pick.picked.connect(self._picked)
        self._pick.confirmed.connect(self.form.submit)
        self._pick.message.connect(self.message)
        self._pick.left.connect(self.left)
        self.form.pick.connect(self._pick.begin)
        self.form.edited.connect(self._pick.forget)
        self._enable()

    def close_document(self) -> None:
        self.close()
        if not self._pick:
            return  # Filen ble aldri åpnet helt.
        self.form.pick.disconnect(self._pick.begin)
        self.form.edited.disconnect(self._pick.forget)
        self._canvas.unsetMapTool(self._pick)
        self._pick.dispose()
        self._session = self._pick = None
        self._enable()

    def close(self) -> None:
        """Skjul skjemaet."""
        if self._pick:
            self._pick.clear()
        self.opened.emit(False)

    def _enable(self) -> None:
        for action in self.actions.values():
            action.setEnabled(self._session is not None and not self._blocked)

    def block(self, on: bool) -> None:
        """Slå av verktøyene mens filen er skjult."""
        self._blocked = on
        self._enable()

    def _open(self, name: str, _checked: bool = False) -> None:
        self.opening.emit()
        self.form.open(self._registry.tools[name])
        self.opened.emit(True)
        self._canvas.setFocus()

    def _picked(self, values: list, done: bool) -> None:
        self.form.fill(values, done)
        if not self._pick.redrawing:
            return
        after, text = None, ""
        if len(values) > 2:
            try:
                result = self._session.preview(self.form.tool.name, self.form.values())
                after, text = result.document, ". ".join(map(str, result.messages))
            except FAILURES as error:
                text = reason(error)
        self._pick.show_change(self._session.document, after)
        self.form.show_result(text)

    def _run(self, values: dict) -> None:
        before = self._session.document
        try:
            result = self._session.run(self.form.tool.name, values)
        except FAILURES as error:
            self.form.show_result(f"Ikke utført. {reason(error)}")
            return
        problems = map(str, (*result.new.rules, *result.new.findings))
        texts = [*map(str, result.messages), *problems]
        if self._session.document is before:
            texts = texts or ["Verktøyet endret ingenting"]
        else:
            self.changed.emit(before)
        self._pick.clear()
        self.form.again()
        self.form.show_result("\n".join(texts or ["Utført"]))
        self.message.emit(". ".join(texts or ["Utført"]))


def saved_files() -> list[str]:
    try:
        files = json.loads(QgsSettings().value(SETTING, "[]"))
    except (TypeError, ValueError):
        return []
    return [file for file in files if isinstance(file, str)] if isinstance(files, list) else []


def _save(files: list[str]) -> None:
    QgsSettings().setValue(SETTING, json.dumps(files))
