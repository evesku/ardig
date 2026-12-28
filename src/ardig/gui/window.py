"""Hovedvinduet: kart, tegnforklaring og knapper."""

from __future__ import annotations

import gc
from pathlib import Path

from qgis.core import QgsProject, QgsSymbolLayerUtils
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtGui import QColor, QKeySequence
from qgis.PyQt.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
)

from ..evaluation import affected_groups
from ..extensions import load_registry
from ..session import Session
from ..sosi import Document, SosiError
from .layers import DocumentLayers, reference_system
from .move_tool import MoveTool
from .style import AREA_TYPES, surface_symbol
from .vertices import VertexFinder

FILTER = "SOSI (*.sos *.SOS);;Alle filer (*)"


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.session: Session | None = None
        self._layers: DocumentLayers | None = None
        self._finder: VertexFinder | None = None
        self._tool: MoveTool | None = None
        self._registry, errors = load_registry()

        self.canvas = QgsMapCanvas(self)
        self.canvas.setCanvasColor(QColor(255, 255, 255))
        self.canvas.enableAntiAliasing(True)
        self.setCentralWidget(self.canvas)
        self.resize(1200, 800)

        bar = self.addToolBar("Fil og redigering")
        bar.setMovable(False)
        self._open = bar.addAction("Åpne", self._choose_file)
        self._open.setShortcut(QKeySequence.StandardKey.Open)
        self._save = bar.addAction("Lagre som", self.save)
        self._save.setShortcut(QKeySequence.StandardKey.Save)
        bar.addSeparator()
        self._undo = bar.addAction("Angre", self.undo)
        self._undo.setShortcut(QKeySequence.StandardKey.Undo)
        self._redo = bar.addAction("Gjør om", self.redo)
        self._redo.setShortcut(QKeySequence.StandardKey.Redo)
        bar.addSeparator()
        self._zoom = bar.addAction("Vis alt", self._zoom_to_all)

        self._legend = QListWidget()
        self._legend.setIconSize(QSize(28, 18))
        self._dock = QDockWidget("Tegnforklaring", self)
        self._dock.setWidget(self._legend)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._dock)

        self._scale = QLabel()
        self.statusBar().addPermanentWidget(self._scale)
        self.canvas.scaleChanged.connect(self._show_scale)
        self._refresh_actions()
        if errors:
            self._error("Utvidelser som ikke ble lastet", "\n".join(map(str, errors)))
        self.statusBar().showMessage("Åpne en SOSI-fil for å begynne")

    # Fil

    def open(self, path: Path) -> bool:
        try:
            session = Session(path, self._registry)
            layers = DocumentLayers(session.document)
            finder = VertexFinder(session.document)
        except (SosiError, OSError) as error:
            self._error("Filen kunne ikke åpnes", str(error))
            return False

        self._close_document()
        self.session, self._layers, self._finder = session, layers, finder
        QgsProject.instance().addMapLayers([layers.surfaces, layers.curves], False)
        self.canvas.setDestinationCrs(reference_system(session.document))
        self.canvas.setLayers([layers.curves, layers.surfaces])
        self._tool = MoveTool(self.canvas, session, finder)
        self._tool.moved.connect(self._after_move)
        self._tool.message.connect(self.statusBar().showMessage)
        self.canvas.setMapTool(self._tool)
        self._fill_legend(layers.area_types)
        self._zoom_to_all()
        self._refresh_actions()

        text = f"{layers.surfaces.featureCount()} flater, {len(session.problems)} feil"
        if layers.hidden:
            text += f". {layers.hidden} flater kan ikke vises"
        self.statusBar().showMessage(f"{text}. Dra i et punkt på en grense for å flytte det")
        # Uten dette kan Pythons minneopprydding gi rykk når et punkt dras.
        gc.collect()
        gc.freeze()
        return True

    def save(self) -> bool:
        if not self.session:
            return False
        old = self.session.path
        suggestion = old.with_name(f"{old.stem}_redigert{old.suffix}")
        name, _ = QFileDialog.getSaveFileName(self, "Lagre som ny fil", str(suggestion), FILTER)
        return bool(name) and self.save_to(Path(name))

    def save_to(self, path: Path) -> bool:
        try:
            self.session.save_as(path)
        except (SosiError, OSError) as error:
            self._error("Filen ble ikke lagret", str(error))
            return False
        self._refresh_actions()
        self.statusBar().showMessage(f"Lagret {path}")
        return True

    def _choose_file(self) -> None:
        if not self._may_discard():
            return
        name, _ = QFileDialog.getOpenFileName(self, "Åpne SOSI-fil", "", FILTER)
        if name:
            self.open(Path(name))

    def _may_discard(self) -> bool:
        """Spør om endringer skal lagres. False betyr at brukeren avbrøt."""
        if not self.session or not self.session.modified:
            return True
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "Endringer er ikke lagret",
            "Vil du lagre endringene som en ny fil?",
            buttons.Save | buttons.Discard | buttons.Cancel,
            buttons.Save,
        )
        if answer == buttons.Save:
            return self.save()
        return answer == buttons.Discard

    def closeEvent(self, event) -> None:
        if self._may_discard():
            event.accept()
        else:
            event.ignore()

    # Redigering

    def undo(self) -> None:
        if self.session and self.session.can_undo:
            self._change(self.session.undo, "Angret")

    def redo(self) -> None:
        if self.session and self.session.can_redo:
            self._change(self.session.redo, "Gjort om")

    def _change(self, action, message: str) -> None:
        self._tool.cancel()
        before = self.session.document
        action()
        self._show(before)
        self.statusBar().showMessage(message)

    def _after_move(self, result) -> None:
        self._show(self.session.previous)
        self.statusBar().showMessage(". ".join(result.messages))

    def _show(self, before: Document) -> None:
        document = self.session.document
        changed = affected_groups(before, document)
        if changed is None:
            raise RuntimeError("Kartet kan ikke vise nye eller fjernede objekter ennå")
        self._layers.update(document, changed)
        self._finder.update(document, changed)
        self._refresh_actions()

    # Visning

    def _refresh_actions(self) -> None:
        session = self.session
        self._save.setEnabled(session is not None)
        self._zoom.setEnabled(session is not None)
        self._undo.setEnabled(session is not None and session.can_undo)
        self._redo.setEnabled(session is not None and session.can_redo)
        name = f"{session.path.name}[*] – " if session else ""
        self.setWindowTitle(f"{name}ARDig")
        self.setWindowModified(session is not None and session.modified)

    def _fill_legend(self, area_types: set[str]) -> None:
        self._legend.clear()
        for code, (label, _) in AREA_TYPES.items():
            if code in area_types:
                icon = QgsSymbolLayerUtils.symbolPreviewIcon(surface_symbol(code), QSize(28, 18))
                self._legend.addItem(QListWidgetItem(icon, label))

    def _zoom_to_all(self) -> None:
        extent = self._layers.curves.extent()
        extent.scale(1.05)
        self.canvas.setExtent(extent)
        self.canvas.refresh()

    def _show_scale(self, scale: float) -> None:
        self._scale.setText(f"1:{scale:,.0f}".replace(",", " "))

    def _error(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    def _close_document(self) -> None:
        if not self._layers:
            return
        self.canvas.unsetMapTool(self._tool)
        self._tool.dispose()
        self.canvas.setLayers([])
        QgsProject.instance().removeMapLayers([self._layers.surfaces.id(), self._layers.curves.id()])
        self.session = self._layers = self._finder = self._tool = None
        gc.unfreeze()

    def dispose(self) -> None:
        """Slipp kartet før QGIS avsluttes."""
        self.canvas.stopRendering()
        self._close_document()
