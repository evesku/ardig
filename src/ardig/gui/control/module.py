"""Det som finner og viser feil i filen: merknader og topologi."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsPointXY
from qgis.PyQt.QtCore import QObject

from ...evaluation import ToolRun
from ...topology import is_area_point
from ..module import Module, Page
from ..workspace import CLOSEST, Workspace
from .remarks_panel import RemarksPanel
from .topology_panel import TopologyPanel


class Control(Module):
    name = "Kontroll"
    icon = "remark"

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(workspace, parent)
        self._add_functions()

        self.remarks = RemarksPanel()
        self.remarks.add_button(self.previous_remark)
        self.remarks.add_button(self.next_remark)
        self.remarks.chosen.connect(self._go_to)

        self.topology = TopologyPanel(self.canvas, *self._topology_actions)
        self.topology.visited.connect(self._visit_fault)
        self.topology.repaired.connect(self._after_repair)
        self.topology.message.connect(workspace.message)
        self.topology.changed.connect(self._show_fault_count)
        workspace.faults_wanted.connect(self._check_topology)
        workspace.chosen_changed.connect(self._follow_chosen)

        self.pages += [
            Page("merknader", "Merknader", self.remarks),
            Page("topologi", "Topologi", self.topology, status="–"),
        ]

    def _add_functions(self) -> None:
        add = self.function
        self.next_remark = add(
            "Neste merknad", lambda: self._step_remark(True), icon="next", key="neste_merknad", default="F8"
        )
        self.previous_remark = add(
            "Forrige merknad", lambda: self._step_remark(False), icon="previous", key="forrige_merknad", default="Shift+F8"
        )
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
            lambda: self.topology.other_choice(),
            "Vis den neste av rettingene som er mulige",
            key="annen_retting",
            default="U",
            repeats=False,
        )
        self._topology_actions = (self.check, self.next_fault, self.previous_fault, self.fix_fault, self.other_fix)

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self.topology.open(self.session)
        self._fill_remarks()

    def update(self, changed: set[int]) -> None:
        self._fill_remarks()
        self.topology.update_document()

    def close(self) -> None:
        self.remarks.clear()
        self.topology.close_document()

    def refresh(self, hidden: bool) -> None:
        # Ingen skal endre eller godkjenne noe de ikke ser.
        for action in (*self._topology_actions, self.next_remark, self.previous_remark):
            action.setEnabled(self.session is not None and not hidden)
        for panel in (self.remarks, self.topology):
            panel.setEnabled(not hidden)
        self.topology.show_marks(not hidden)

    # Merknader

    def _fill_remarks(self) -> None:
        document = self.session.document
        self.remarks.fill(document, document.known_problems, self.workspace.layers.remarks)
        self.workspace.pages.set_status(self.remarks, str(self.remarks.count or "ingen"))

    def _step_remark(self, forward: bool) -> None:
        self.workspace.pages.show_page(self.remarks)
        if self.session and self.remarks.step(forward) is None:
            self.workspace.message.emit("Ingen flater har merknader")

    def _go_to(self, index: int) -> None:
        """Velg flaten, og vis den med litt av det som ligger rundt."""
        self.workspace.keep_drawing()
        self.workspace.select(index)
        if index not in self.workspace.layers.areas and is_area_point(self.session.document.groups[index]):
            self.workspace.show_spot(self.workspace.layers.outline(index).asPoint())
            self.workspace.description_outdated.emit()
            return
        extent = self.workspace.layers.outline(index).boundingBox()
        if not extent.isNull():
            extent.scale(2)
            self.canvas.setExtent(extent)
            if self.canvas.scale() < CLOSEST:
                self.canvas.zoomScale(CLOSEST)
            self.canvas.refresh()
        self.workspace.description_outdated.emit()

    def _follow_chosen(self) -> None:
        self.remarks.follow(self.workspace.chosen[-1] if self.workspace.chosen else None)

    # Topologi

    def _check_topology(self) -> None:
        if self.session:
            self.workspace.pages.show_page(self.topology)
            self.topology.find()

    def _step_fault(self, forward: bool) -> None:
        if self.session and self.workspace.ready_to_move():
            self.workspace.pages.show_page(self.topology)
            self.topology.step(forward)

    def _repair_fault(self) -> None:
        if self.session and self.workspace.ready_to_move():
            self.topology.repair()

    def _after_repair(self, result: ToolRun) -> None:
        self.workspace.edited.emit(self.session.previous)
        self.workspace.message.emit(". ".join(result.messages))

    def _visit_fault(self, place: QgsPointXY, farthest: float) -> None:
        self.workspace.keep_drawing()
        self.workspace.select(None)
        self.workspace.show_spot(place, farthest)

    def _show_fault_count(self) -> None:
        faults = self.topology.faults
        self.workspace.pages.set_status(self.topology, "–" if faults is None else str(len(faults) or "ingen"))
