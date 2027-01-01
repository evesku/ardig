"""Det som gjelder geometrien og flatene: feil i topologien, og flatedanning.

Flatedanningen står i menyen og raden til denne modulen, men den bruker tegneverktøyene, så koden
står i Redigering. «Knytt sammen ender» er omvendt: den står i Redigering, men bruker «Glippe til»
herfra. Vinduet flytter funksjonene.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsPointXY
from qgis.PyQt.QtCore import QObject

from ...evaluation import ToolRun
from ..module import Function, Module, Page
from ..workspace import Workspace
from .join_tool import JoinTool
from .topology_panel import TopologyPanel


class Topology(Module):
    name = "Topologi"
    icon = "form"

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(workspace, parent)
        self.join_tool: JoinTool | None = None
        self._add_functions()

        self.panel = TopologyPanel(self.canvas, *self._actions)
        self.panel.visited.connect(self._visit_fault)
        self.panel.repaired.connect(self._after_repair)
        self.panel.message.connect(workspace.message)
        self.panel.changed.connect(self._show_fault_count)
        workspace.faults_wanted.connect(self._check_topology)
        workspace.tool_changed.connect(lambda: self.join.setChecked(False))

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
        self.fix_everything = add(
            "Rett alt",
            self._repair_all,
            "Rett alle feilene der rettingen er gitt. De andre står igjen, og Ctrl+Z angrer alt",
            key="rett_alle_topologifeil",
            default="Shift+Y",
            repeats=False,
        )
        self.join = add(
            "Knytt sammen ender",
            self._join_changed,
            "Klikk i kartet, så møtes de løse endene som er nær nok",
            icon="knot",
            pair="ender",
            key="knytt_ender",
            default="Shift+H",
            checkable=True,
            mode=True,
        )
        self._actions = (self.check, self.next_fault, self.previous_fault, self.fix_fault, self.other_fix, self.fix_everything)

    def hand_over_joining(self) -> Function:
        """«Knytt sammen ender», som står i modulen Redigering. Den virker fortsatt herfra."""
        joining = next(function for function in self.functions if function.action is self.join)
        self.functions.remove(joining)
        return joining

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.panel.open(self.session)
        self.join_tool = JoinTool(self.canvas, self.session, self.panel.tolerance.value)
        self.join_tool.joined.connect(self._after_join)
        self.join_tool.message.connect(self.workspace.message)
        self.join_tool.left.connect(self.workspace.stop_tool)

    def update(self, changed: set[int]) -> None:
        self.panel.update_document()

    def close(self) -> None:
        self.panel.close_document()
        self.canvas.unsetMapTool(self.join_tool)
        self.join_tool.dispose()
        self.join_tool = None
        self.join.setChecked(False)

    def refresh(self, hidden: bool) -> None:
        # Ingen skal endre noe de ikke ser.
        for action in (*self._actions, self.join):
            action.setEnabled(self.session is not None and not hidden)
        self.panel.setEnabled(not hidden)
        self.panel.show_marks(not hidden)

    # Feilene

    def _repair_all(self) -> None:
        if self.session and self.workspace.ready_to_move():
            self.workspace.pages.show_page(self.panel)
            self.panel.repair_all()

    def _join_changed(self) -> None:
        if not self.join.isChecked():
            self.workspace.stop_tool()
            return
        self.workspace.tools.release_tools()
        self.join.setChecked(True)  # Å slippe de andre verktøyene slo av dette også.
        self.join_tool.start()

    def _after_join(self, result: ToolRun) -> None:
        self._after_repair(result)
        self.panel.recheck()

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
