"""Det som fører brukeren gjennom filen: søk, arbeidsliste og skanning."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsMapLayer, QgsPointXY, QgsSettings
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import QMessageBox

from ...details import Filling
from ...evaluation import FAILURES
from ...query import QueryError, Record
from ...scan import Scan, Tile
from ...topology import is_area_point, is_point
from ...worklist import SavedLists, Worklist
from ..common import reason
from ..keys import FieldKey
from ..module import Module, Page
from ..theme import Theme
from ..workspace import Workspace
from .approved_layers import ApprovedLayers
from .scan_panel import ScanPanel
from .search_panel import SearchPanel
from .worklist_panel import WorklistPanel

WORKLISTS, SCAN = "arbeidslister", "skanning"
"""Navnene i filen med fremdriften."""
OLD_WORKLIST = "arbeidsliste"
"""Godkjenningene fra da alle filer hadde den samme arbeidslisten."""
NO_LIST = "Ingen arbeidsliste ennå. Lag en spørring med Ctrl+E, og trykk på «Lag arbeidsliste»"
OBJECTS = {"flater": "Flate", "grenser": "Grense"}
SHOW_APPROVED = "ardig/godkjente_i_kartet"


class Workflow(Module):
    name = "Arbeidsflyt"
    icon = "list"

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(workspace, parent)
        self.worklist: Worklist | None = None
        self._lists = SavedLists()
        self.scan: Scan | None = None
        self._scan_scale = 0.0
        """Målestokken for rutene i skanningen."""
        self._approved: ApprovedLayers | None = None
        self._marked_approved: frozenset[int] = frozenset()
        self._add_functions()

        self.worklist_panel = WorklistPanel()
        for action in (self.back, self.forward, self.restart):
            self.worklist_panel.add_button(action)
        self.worklist_panel.add_button(self.approve, named=True)
        self.worklist_panel.chosen.connect(self._go_to_listed)
        self.worklist_panel.suggested.connect(lambda: self._start_list(self.worklist_panel.suggestion.text()))

        self.scan_panel = ScanPanel()
        self.scan_panel.add_button(self.scan_action)
        self.scan_panel.add_button(self.restart_scan, below=True)
        self.scan_panel.overview.clicked.connect(lambda n, e: workspace.center_on(QgsPointXY(e, n)))
        canvas = workspace.canvas
        canvas.extentsChanged.connect(lambda: self.scan_panel.overview.show_view(canvas.extent()))

        self.search = SearchPanel(canvas)
        for action in (self.previous_hit, self.next_hit, self.select_hits):
            self.search.add_button(action)
        self.search.add_main_button(self.make_list)
        self.search.add_bulk_button(self.edit_hits)
        self.search.bulk.applied.connect(self._fill_hits)
        self.search.bulk.closed.connect(canvas.setFocus)
        self.search.listed.connect(self._list_hits)
        self.search.chosen.connect(self._go_to_hit)
        self.search.changed.connect(self._show_hits)
        self.search.left.connect(canvas.setFocus)
        FieldKey(self.search.field, self.search_action)

        self.pages += [
            Page("arbeidsliste", "Arbeidsliste", self.worklist_panel),
            Page("skanning", "Skanning", self.scan_panel),
            Page("sok", "Spørring", self.search, status="–"),
        ]

    def _add_functions(self) -> None:
        add = self.function
        self.search_action = add(
            "Spørring",
            self._start_search,
            "Finn flater, grenser og punkter etter egenskaper og størrelse",
            icon="search",
            key="sok",
            default="Ctrl+E",
            words="søk utvalg finn objekter",
        )
        self.next_hit = add("Neste treff", lambda: self._step_hit(True), icon="next", key="neste_treff", default="F3")
        self.previous_hit = add(
            "Forrige treff", lambda: self._step_hit(False), icon="previous", key="forrige_treff", default="Shift+F3"
        )
        self.select_hits = add(
            "Velg alle treff",
            self._select_all_hits,
            "Velg alle flatene i treffene, så du kan endre dem samlet",
            icon="select",
            key="velg_treff",
            default="Ctrl+A",
        )
        self.edit_hits = add(
            "Endre alle treff",
            self._edit_hits,
            "Gi alle treffene de samme egenskapene, for eksempel datoene som mangler",
            icon="select",
            key="endre_treff",
            default="Ctrl+Shift+A",
        )
        self.make_list = add(
            "Lag arbeidsliste",
            self._list_hits,
            "Gå gjennom treffene ett etter ett, med Neste og Forrige",
            icon="list",
            key="lag_arbeidsliste",
            default="Ctrl+Return",
        )
        self.forward = add(
            "Neste i arbeidslisten",
            self._step_forward,
            "Gå til den neste i arbeidslisten, eller til den neste ruten i skanningen",
            icon="skip",
            key="neste_i_listen",
            default="Space",
            repeats=False,
        )
        self.back = add(
            "Forrige i arbeidslisten",
            self._step_back,
            "Gå til den forrige i arbeidslisten, eller til den forrige ruten i skanningen",
            icon="back",
            key="forrige_i_listen",
            default="Shift+Space",
        )
        self.approve = add(
            "Godkjenn",
            self._approve_chosen,
            "Godkjenn det som er valgt i arbeidslisten, eller fjern godkjenningen",
            icon="check",
            key="godkjenn",
            default="Z",
            checkable=True,
        )
        self.approved_action = add(
            "Godkjente i kartet",
            self._approved_changed,
            "Merk de godkjente i arbeidslisten i kartet: grønn skravur på flater, hake ved punkt",
            icon="eye",
            key="godkjente_i_kartet",
            default="Shift+Z",
            checkable=True,
            checked=QgsSettings().value(SHOW_APPROVED, True, type=bool),
        )
        self.scan_action = add(
            "Skann kartet",
            self._scan_changed,
            "Gå gjennom hele kartet rute for rute, i målestokken det har nå",
            icon="scan",
            key="skann",
            default="R",
            checkable=True,
        )
        self.restart = add("Begynn på nytt", self._restart_worklist, "Begynn på arbeidslisten på nytt", icon="restart", listed=False)
        self.restart_scan = add("Begynn på nytt", self._restart_scanning, "Begynn på skanningen på nytt", icon="restart", listed=False)

    # Modulen

    @property
    def layers(self) -> list[QgsMapLayer]:
        layers = self.workspace.layers
        approved = []
        if self._approved and self.approved_action.isChecked() and not (layers and layers.plain):
            approved = self._approved.shown
        return [*self.search.layers, *approved]

    def open(self, saved: Mapping[str, Any]) -> None:
        """Hent arbeidslisten brukeren holdt på med. Uten en er panelet tomt til brukeren lager den."""
        session = self.workspace.session
        if saved.get(SCAN):
            self.scan = Scan(session.document)
            self.scan.restore(saved[SCAN])
        self._fill_scan()
        self.search.open(session, self.workspace.layers)
        self._approved, self._marked_approved = ApprovedLayers(session), frozenset()
        definition = session.specification.worklist if session.specification else None
        name = definition.name if definition else ""
        self._lists = SavedLists(saved.get(WORKLISTS), saved.get(OLD_WORKLIST), name)
        self.worklist_panel.clear(name)
        self.workspace.pages.set_status(self.worklist_panel, "ingen")
        self.workspace.pages.bring_forward(self.worklist_panel)
        if search := self._lists.search:
            try:
                self._set_list(search)
            except QueryError as error:
                self.workspace.message.emit(f"Arbeidslisten «{search}» kan ikke brukes. {error}")

    def update(self, changed: set[int]) -> None:
        self.search.update_document(changed)
        if self.worklist is not None:
            self.worklist.update()
            # Et godkjent objekt kan ha fått en ny form.
            self._fill_worklist(redraw=bool(changed))

    def close(self) -> None:
        self.search.close_document()
        self.worklist = self.scan = self._approved = None
        self._stop_scanning()
        self.worklist_panel.clear()
        self.scan_panel.fill(None)
        self.workspace.pages.bring_forward(self.worklist_panel)

    def state(self) -> dict[str, Any]:
        if self.worklist is not None:
            self._lists.keep(self.worklist)
        parts = {WORKLISTS: self._lists, SCAN: self.scan}
        return {name: state for name, part in parts.items() if part and (state := part.state())}

    def refresh(self, hidden: bool) -> None:
        usable = self.workspace.session is not None and not hidden
        for function in self.functions:
            function.action.setEnabled(usable)
        self.restart.setEnabled(usable and self.worklist is not None)
        for page in self.pages:
            page.content.setEnabled(not hidden)

    def set_theme(self, theme: Theme) -> None:
        self.scan_panel.overview.set_theme(theme)

    # Arbeidslisten

    def _set_list(self, search: str) -> None:
        """Bytt til treffene i dette søket. Framdriften i den forrige listen huskes."""
        if self.worklist is not None:
            self._lists.keep(self.worklist)
        finder = self.search.finder
        worklist = Worklist(finder, finder.parse(search), search)
        self._lists.open(worklist)
        self.worklist = worklist
        self._fill_worklist()

    def _list_hits(self) -> None:
        if not self.workspace.session:
            return
        if text := self.search.take_text():
            self._start_list(text)
        else:
            self.workspace.message.emit("Ingen treff å lage arbeidsliste av. Skriv hva du vil finne i feltet for spørringen")

    def _start_list(self, search: str) -> None:
        """Lag listen, og gå til den første, eller dit brukeren var sist."""
        self._stop_scanning()
        if not self.workspace.ready_to_move():
            return
        self._set_list(search)
        self.workspace.actions_outdated.emit()
        self.workspace.canvas.setFocus()
        self._visit(self.worklist.next())

    def _step_forward(self) -> None:
        if not self._can_visit():
            return
        if self._scanning:
            # Er kartet flyttet litt, er det også sett. Er det zoomet ut, vises det for smått til det.
            close = self.workspace.canvas.scale() <= self._scan_scale * 1.01
            self.scan.approve(*([self._tile_in_view()] if close else []))
            self._show_tile(self._next_tile())
            self.state_changed.emit()
            return
        if self.worklist.current is None and (chosen := self._chosen_in_list()):
            self.worklist.visit(chosen[-1])
        self._visit(self.worklist.next())

    def _step_back(self) -> None:
        if not self._can_visit():
            return
        if self._scanning:
            if tile := self.scan.back():
                self._show_tile(tile)
                self.state_changed.emit()
            else:
                self.workspace.message.emit("Dette er den første ruten")
            return
        self._visit(self.worklist.previous())

    def _chosen_in_list(self) -> list[int]:
        """Serienumrene til det som er valgt i kartet og er med i arbeidslisten."""
        serials = [self.workspace.session.document.groups[index].serial for index in self.workspace.chosen]
        return [serial for serial in (*serials, *self.workspace.curves) if serial in self.worklist]

    def _approve_chosen(self) -> None:
        """Godkjenn det som er valgt, eller det listen står på når ingenting er valgt. Kartet blir stående."""
        self.approve.setChecked(False)  # Knappen viser om objektet er godkjent, og settes av _fill_worklist.
        if not self.workspace.session:
            return
        if self.worklist is None:
            self.workspace.message.emit(NO_LIST)
            return
        serials = self._chosen_in_list()
        if not serials and not (self.workspace.chosen or self.workspace.curves) and self.worklist.current in self.worklist:
            serials = [self.worklist.current]
        if not serials:
            self._fill_worklist()
            self.workspace.message.emit("Det som er valgt, er ikke med i arbeidslisten")
            return
        approved = self.worklist.toggle(*serials)
        self._fill_worklist()
        which = self._object_name(serials[0]) if len(serials) == 1 else f"{len(serials)} objekter"
        self.workspace.message.emit(f"{which} er godkjent" if approved else f"{which} er ikke godkjent lenger")
        self.state_changed.emit()

    def _object_name(self, serial: int) -> str:
        return f"{OBJECTS.get(self.worklist[serial].kind, 'Punkt')} {serial}"

    def _restart_worklist(self) -> None:
        if self.worklist is None:
            return
        count = len(self.worklist.approved)
        if not count or self._confirm(f"Vil du fjerne godkjenningen av {count} objekter, og begynne på arbeidslisten på nytt?"):
            self.worklist.restart()
            self._fill_worklist()
            self.state_changed.emit()

    def _fill_worklist(self, redraw: bool = False) -> None:
        worklist = self.worklist
        self.worklist_panel.fill(self.search.finder, worklist)
        self._mark_approved(redraw)
        here = f"{worklist.position} av " if worklist.position else ""
        self.workspace.pages.set_status(self.worklist_panel, f"{here}{len(worklist)}")
        self.approve.setChecked(worklist.current in worklist.approved)

    def _mark_approved(self, redraw: bool) -> None:
        """Merk de godkjente i kartet på nytt når de er andre enn sist, eller ``redraw`` sier at de kan se annerledes ut."""
        approved = frozenset(self.worklist.approved)
        if self._approved is None or (approved == self._marked_approved and not (redraw and approved)):
            return
        records = (self.worklist[serial] for serial in sorted(approved))
        shapes = ((record.kind, self.search.geometry(record)) for record in records)
        self._approved.fill((kind, shape) for kind, shape in shapes if shape)
        self._marked_approved = approved
        self.layers_changed.emit()

    def _approved_changed(self) -> None:
        on = self.approved_action.isChecked()
        QgsSettings().setValue(SHOW_APPROVED, on)
        self.layers_changed.emit()

    def _go_to_listed(self, serial: int) -> None:
        self._stop_scanning()
        if self._can_visit():
            self._visit(self.worklist.visit(serial))

    def _can_visit(self) -> bool:
        if not self.workspace.session:
            return False
        if self.worklist is None and not self._scanning:
            self.workspace.message.emit(NO_LIST)
            return False
        return self.workspace.ready_to_move()

    def _visit(self, serial: int | None) -> None:
        self._fill_worklist()
        self.workspace.pages.show_page(self.worklist_panel)
        if serial is None:
            empty = "er tom" if not len(self.worklist) else "er gjennomgått, og alle er godkjent"
            self.workspace.message.emit(f"Arbeidslisten {empty}")
            return
        record = self.worklist[serial]
        self._show_object(record)
        if record.kind == "grenser":
            self.workspace.choose_curve(serial)
            self.workspace.description_outdated.emit()
        self.workspace.message.emit(f"{self._object_name(serial)}. {self.worklist_panel.status.text()}")
        self.state_changed.emit()

    def _show_object(self, record: Record) -> None:
        """Vis objektet i den målestokken brukeren har, hvis det får plass. En flate blir også valgt."""
        self.workspace.keep_drawing()
        point = is_point(record.group)
        self.workspace.select(record.index if record.kind == "flater" or point else None)
        if point:
            self.workspace.show_spot(self.workspace.layers.outline(record.index).asPoint())
        elif geometry := self.search.geometry(record):
            extent = geometry.boundingBox()
            extent.grow(1)  # Et punkt og en rett linje har ingen flate å zoome til.
            self.workspace.show_extent(extent)
        self.workspace.description_outdated.emit()

    # Skanning

    def _fill_scan(self) -> None:
        self.scan_panel.fill(self.scan)
        done = self.scan is not None and self.scan.seen >= self.scan.cells
        share = f"{int(self.scan.share * 100)} % sett" if self.scan else "ikke startet"
        self.workspace.pages.set_status(self.scan_panel, "ferdig" if done else share)

    @property
    def _scanning(self) -> bool:
        return self.scan_action.isChecked()

    def _scan_changed(self) -> None:
        """Start, bytt målestokk, eller avslutt når kartet er i målestokken det skannes i."""
        changed = abs(self.workspace.canvas.scale() / self._scan_scale - 1) > 0.01 if self._scan_scale else True
        if not self._scanning and not changed:
            self._stop_scanning()
            self.workspace.message.emit("Skanningen er avsluttet. ARDig husker hva du har sett")
            return
        self.scan_action.setChecked(True)
        if not self._can_visit():
            self.scan_action.setChecked(self._scan_scale > 0)
            return
        self.scan = self.scan or Scan(self.workspace.session.document)
        self._scan_scale = self.workspace.canvas.scale()
        self._show_tile(self._next_tile())

    def _stop_scanning(self) -> None:
        self.scan_action.setChecked(False)
        self._scan_scale = 0.0

    def _next_tile(self) -> Tile | None:
        # Er kartet zoomet for å se nærmere på noe, har rutene likevel målestokken fra starten.
        self.workspace.canvas.zoomScale(self._scan_scale)
        view = self._tile_in_view()
        return self.scan.move(view.height, view.width)

    def _tile_in_view(self) -> Tile:
        view = self.workspace.canvas.extent()
        return Tile(view.center().y(), view.center().x(), view.height(), view.width())

    def _show_tile(self, tile: Tile | None) -> None:
        self._fill_scan()
        self.workspace.pages.show_page(self.scan_panel)
        if tile is None:
            self._stop_scanning()
            self.workspace.message.emit("Hele kartet er sett")
            return
        self.workspace.keep_drawing()
        # Ellers ville hurtigklassene gjelde en flate som ikke vises lenger.
        self.workspace.select(None)
        self.workspace.canvas.zoomScale(self._scan_scale)
        self.workspace.center_on(QgsPointXY(tile.east, tile.north))
        scale = f"{self._scan_scale:,.0f}".replace(",", " ")
        self.workspace.message.emit(f"Skanner i 1:{scale}. {self.scan_panel.status.text()}")

    def _restart_scanning(self) -> None:
        if not self.scan or not self._confirm("Vil du fjerne det du har sett, og begynne på skanningen på nytt?"):
            return
        self.scan.restart()
        self._stop_scanning()
        self._fill_scan()
        self.state_changed.emit()

    def _confirm(self, question: str) -> bool:
        buttons = QMessageBox.StandardButton
        chosen = buttons.Yes | buttons.Cancel
        return QMessageBox.question(self.workspace.canvas.window(), "Begynn på nytt", question, chosen, buttons.Cancel) == buttons.Yes

    # Søk

    def _start_search(self) -> None:
        if self.workspace.session:
            self.workspace.pages.show_page(self.search)
            self.search.start()

    def _step_hit(self, forward: bool) -> None:
        if not self.workspace.session:
            return
        self.workspace.pages.show_page(self.search)
        if self.search.step(forward) is None:
            self.workspace.message.emit("Ingen treff å gå til. Skriv hva du vil finne i feltet for spørringen")

    def _go_to_hit(self, record: Record) -> None:
        self._show_object(record)
        hits = self.search.hits
        self.workspace.message.emit(f"Treff {hits.row + 1} av {len(hits)}")

    def _select_all_hits(self) -> None:
        if not self.workspace.session:
            return
        groups = self.workspace.session.document.groups
        indexes = [
            record.index
            for record in self.search.hits.records
            if record.kind == "flater" or is_area_point(groups[record.index])
        ]
        # Punkt uten arealtype har ingen klasse, så sammen med flater ville de sperret for den.
        indexes = indexes or [record.index for record in self.search.hits.records if is_point(groups[record.index])]
        if not indexes:
            self.workspace.message.emit("Ingen flater eller punkt i treffene å velge")
            return
        self.workspace.keep_drawing()
        self.workspace.choose(indexes)
        self.workspace.description_outdated.emit()
        self.workspace.canvas.setFocus()
        flat = any(groups[index].name == "FLATE" for index in indexes)
        what = "flater" if flat else "punkt"
        self.workspace.message.emit(f"{len(indexes)} {what} er valgt. Hurtigklassene og listene i panelet gjelder alle")

    def _edit_hits(self) -> None:
        if not self.workspace.session:
            return
        self.workspace.pages.show_page(self.search)
        if not self.workspace.session.specification:
            self.workspace.message.emit("Endre alle treff krever en spesifikasjon")
        elif not self.search.open_bulk():
            self.workspace.message.emit("Ingen treff å endre. Skriv hva du vil finne i feltet for spørringen")

    def _fill_hits(self, plan: list[Filling]) -> None:
        """Skriv verdiene, i ett steg som kan angres."""
        session = self.workspace.session
        if not session or not self.workspace.ready_to_move():
            return
        steps = [{"objekt": list(f.change), "sett": [f"{f.path}={f.value}"]} for f in plan if f.change]
        before = session.document
        try:
            session.run("påkrevd", *steps)
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke endret. {reason(error)}")
            return
        count = len({serial for step in steps for serial in step["objekt"]})
        self.search.close_bulk()
        self.workspace.edited.emit(before)
        self.workspace.canvas.setFocus()
        which = "1 objekt" if count == 1 else f"{count} objekter"
        self.workspace.message.emit(f"{which} er endret. Ctrl+Z angrer alt")

    def _show_hits(self) -> None:
        count = len(self.search.hits)
        self.workspace.pages.set_status(self.search, str(count) if self.search.searching else "–")
        self.layers_changed.emit()
