"""Det som gjelder geometrien og flatene: feil i topologien, og flatedanning.

Flatedanningen står i menyen og raden til denne modulen, men den bruker tegneverktøyene, så koden
står i Redigering. Vinduet flytter funksjonene hit.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsPointXY
from qgis.PyQt.QtCore import QObject

from ...evaluation import ToolRun
from ..module import Module, Page
from ..workspace import Workspace
from .topology_panel import TopologyPanel


class Topology(Module):
    name = "Topologi"
    icon = "form"

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(workspace, parent)
        self._add_functions()

        self.panel = TopologyPanel(self.canvas, *self._actions)
        self.panel.visited.connect(self._visit_fault)
        self.panel.repaired.connect(self._after_repair)
        self.panel.message.connect(workspace.message)
        self.panel.changed.connect(self._show_fault_count)
        workspace.faults_wanted.connect(self._check_topology)

        self.pages.append(Page("topologi", "Topologi", self.panel, status="–"))

    def _add_functions(self) -> None:
        add = self.function
        self.check = add(
            "Finn feil i topologien",
            self._check_topology,
            "Finn glipper, løse ender, doble grenser og andre feil som hindrer flatedanning",
            key="finn_topologifeil",
            default="O",
            repeats=False,
        )
        self.next_fault = add(
            "Neste topologifeil",
            lambda: self._step_fault(True),
            icon="next",
            key="neste_topologifeil",
            default="J",
            repeats=False,
        )
        self.previous_fault = add(
            "Forrige topologifeil",
            lambda: self._step_fault(False),
            icon="previous",
            key="forrige_topologifeil",
            default="Shift+J",
            repeats=False,
        )
        self.fix_fault = add(
            "Rett topologifeil",
            self._repair_fault,
            "Utfør rettingen som vises i kartet, og gå til den neste feilen",
            key="rett_topologifeil",
            default="Y",
            repeats=False,
        )
        self.other_fix = add(
            "Annen retting",
            lambda: self.panel.other_choice(),
            "Vis den neste av rettingene som er mulige",
            key="annen_retting",
            default="U",
            repeats=False,
        )
        self._actions = (self.check, self.next_fault, self.previous_fault, self.fix_fault, self.other_fix)

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.panel.open(self.session)

    def update(self, changed: set[int]) -> None:
        self.panel.update_document()

    def close(self) -> None:
        self.panel.close_document()

    def refresh(self, hidden: bool) -> None:
        # Ingen skal endre noe de ikke ser.
        for action in self._actions:
            action.setEnabled(self.session is not None and not hidden)
        self.panel.setEnabled(not hidden)
        self.panel.show_marks(not hidden)

    # Feilene

    def _check_topology(self) -> None:
        if self.session:
            self.workspace.pages.show_page(self.panel)
            self.panel.find()

    def _step_fault(self, forward: bool) -> None:
        if self.session and self.workspace.ready_to_move():
            self.workspace.pages.show_page(self.panel)
            self.panel.step(forward)

    def _repair_fault(self) -> None:
        if self.session and self.workspace.ready_to_move():
            self.panel.repair()

    def _after_repair(self, result: ToolRun) -> None:
        self.workspace.edited.emit(self.session.previous)
        self.workspace.message.emit(". ".join(result.messages))

    def _visit_fault(self, place: QgsPointXY, farthest: float) -> None:
        self.workspace.keep_drawing()
        self.workspace.select(None)
        self.workspace.show_spot(place, farthest)

    def _show_fault_count(self) -> None:
        faults = self.panel.faults
        self.workspace.pages.set_status(self.panel, "–" if faults is None else str(len(faults) or "ingen"))
