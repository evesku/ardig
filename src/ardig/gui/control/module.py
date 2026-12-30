"""Det som gjelder egenskapene og verdiene i filen: merknadene."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.PyQt.QtCore import QObject

from ...topology import is_area_point
from ..module import Module, Page
from ..workspace import CLOSEST, Workspace
from .remarks_panel import RemarksPanel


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

        workspace.chosen_changed.connect(self._follow_chosen)

        self.pages.append(Page("merknader", "Merknader", self.remarks))

    def _add_functions(self) -> None:
        add = self.function
        self.next_remark = add(
            "Neste merknad", lambda: self._step_remark(True), icon="next", key="neste_merknad", default="F8"
        )
        self.previous_remark = add(
            "Forrige merknad", lambda: self._step_remark(False), icon="previous", key="forrige_merknad", default="Shift+F8"
        )

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        self._fill_remarks()

    def update(self, changed: set[int]) -> None:
        self._fill_remarks()

    def close(self) -> None:
        self.remarks.clear()

    def refresh(self, hidden: bool) -> None:
        # Ingen skal godkjenne noe de ikke ser.
        for action in (self.next_remark, self.previous_remark):
            action.setEnabled(self.session is not None and not hidden)
        self.remarks.setEnabled(not hidden)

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
