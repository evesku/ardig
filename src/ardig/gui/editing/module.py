"""Det som endrer dataene: tegneverktøyene, egenskapene, hurtigklassene og registreringen."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date
from functools import partial
from typing import Any

from qgis.core import QgsGeometry, QgsPointXY, QgsSettings
from qgis.PyQt.QtCore import QObject, Qt
from qgis.PyQt.QtGui import QAction, QKeySequence
from qgis.PyQt.QtWidgets import QLabel, QMessageBox

from ...copying import copyable
from ...details import CODE, detail, kind_of, leaf, optional_properties, other_properties, parsed, required_properties
from ...evaluation import FAILURES, ToolRun
from ...extensions import ToolResult
from ...merge import merge_order, neighbours
from ...properties import free_text, with_initials
from ...rules import AllowedCombinations, FreeText, Specification, coded, object_value
from ...sosi import Document, Group, SosiError
from ...topology import CURVES, is_area_point, is_point, surface_area
from ..common import REACH, reason
from ..keys import FieldKey, KeyLine, key_text
from ..module import Function, Module, Page
from ..theme import Theme, icon
from ..view.panels import PROPERTIES
from ..view.style import area_text
from ..workspace import Workspace
from .copy_tool import CopyDialog, CopyTool, group_name
from .island_tool import IslandTool
from .line_tool import LineTool, SurfaceTool
from .loose_tools import BoundaryTool, FormTool, PointTool
from .merge_tool import MergeTool
from .move_tool import ON_LINE, MoveTool
from .learner import Learner
from .pattern_model import MEGABYTES, PatternModel, patterns_available
from .quick_classes import COUNT, Class, QuickClasses
from .redraw_tool import RedrawTool, extends
from .remove_point_tool import RemovePointTool
from .registration_panel import RegistrationPanel
from .split_boundary_tool import (
    AddPointTool,
    JoinBoundaryTool,
    LoosenTool,
    RemoveNodeTool,
    SetNodeTool,
    SplitBoundaryTool,
)
from .split_tool import SplitTool
from .surface_panel import Fold, PropertiesPanel, SurfacePanel, area_type


SUGGEST = "ardig/forslag"
"""Om det foreslås hvordan linjen går videre. Huskes."""
FOLLOW = "ardig/folg_siste_punkt"
"""Om kartet sentreres på det nyeste punktet mens det tegnes. Huskes."""
ANY, FORMED, LOOSE = "Alle filer", "Krever flater", "Uten flater"
"""Overskriftene i verktøylinjen, etter hva filen må ha for at funksjonene skal virke."""


class Editing(Module):
    name = "Redigering"
    icon = "edit"

    def __init__(self, workspace: Workspace, parent: QObject):
        super().__init__(workspace, parent)
        workspace.tools = self
        self.move_tool: MoveTool | None = None
        self.split_tool: SplitTool | None = None
        self.merge_tool: MergeTool | None = None
        self.redraw_tool: RedrawTool | None = None
        self.remove_tool: RemovePointTool | None = None
        self.cut_tool: SplitBoundaryTool | None = None
        self.island_tool: IslandTool | None = None
        self.boundary_tool: BoundaryTool | None = None
        self.point_tool: PointTool | None = None
        self.form_tool: FormTool | None = None
        self.copy_tool: CopyTool | None = None
        self._editing = False
        """Om egenskapene til det som er valgt, kan endres."""
        self._last_class: Class | None = None
        """Klassen som sist ble satt eller hentet."""
        self.new_class: Class | None = None
        """Klassen de neste nye flatene får, valgt før eller mens de tegnes."""
        self._drawn: int | None = None
        """Gruppenummeret til flaten som nettopp ble tegnet, til verktøyet avsluttes."""
        self._copy_choices: dict[str, bool] = {}
        """Egenskapene brukeren har slått av eller på når noe ble kopiert."""
        self._copied: tuple[int, set[str] | None] | None = None
        """Gruppen det sist ble kopiert fra, og hvilke egenskaper. None er alle."""
        self._incomplete = False
        """Om noe måtte rettes før resten av flatene kunne dannes."""
        self._theme: Theme | None = None
        self._forming = "make_all"
        """Ikonet til knappen som danner eller fjerner alle flatene."""
        self._add_functions()

        self.surface = SurfacePanel()
        self.surface.editor.chosen.connect(self.change_properties)
        self.surface.text.written.connect(self._change_text)
        self.surface.text.left.connect(self.canvas.setFocus)
        for editor in (self.surface.details, self.surface.optional.details):
            editor.chosen.connect(self._change_detail)
            editor.left.connect(self.canvas.setFocus)
        self.surface.others.chosen.connect(self._change_other)
        self.surface.others.new.added.connect(self._add_property)
        self.surface.others.left.connect(self.canvas.setFocus)
        FieldKey(self.surface.text, self.write)
        self.registration = RegistrationPanel()
        self.registration_fold = Fold("Registrering", self.registration)
        self.registration.changed.connect(self._registration_changed)
        self.properties = PropertiesPanel(self.surface, self.registration_fold, self.registration)
        self.quick = QuickClasses()
        self.quick.add_button(self.edit_classes)
        self.quick.chosen.connect(lambda number: self.use_quick_class(number, pointing=False))
        self.quick.add_keys(KeyLine((self.fetch_class, "Hent"), (self.repeat_class, "Gjenta")))
        self.class_label = QLabel()
        """Klassen de neste nye flatene eller punktene får, til linjen nederst i vinduet."""
        self.pages += [
            Page("egenskaper", "Egenskaper", self.properties),
            Page("hurtigklasser", "Hurtigklasser", self.quick),
        ]

        workspace.leaving.connect(self.surface.commit)
        workspace.chosen_changed.connect(self._chosen_changed)
        workspace.curve_changed.connect(self._show_details)
        workspace.description_outdated.connect(self.show_surface)
        workspace.pointer_left.connect(self._pointer_left)
        workspace.photo_date_chosen.connect(self.use_photo_date)
        self.registration.dates_wanted.connect(workspace.photo_dates_wanted)
        self.registration.suggested.connect(self.use_photo_date)
        workspace.photo_dates_found.connect(self.registration.suggest)

    def hand_over_forming(self) -> list[Function]:
        """Funksjonene for flatedanning, som står i modulen Topologi. De virker fortsatt herfra."""
        forming = {self.form, self.form_one, self.dissolve_one}
        given = [function for function in self.functions if function.action in forming]
        self.functions = [function for function in self.functions if function.action not in forming]
        return given

    def take_joining(self, joining: Function) -> None:
        """«Knytt sammen ender», som bruker grensen fra modulen Topologi, ved siden av «Løsne ender»."""
        place = next(i for i, function in enumerate(self.functions) if function.action is self.loosen)
        self.functions.insert(place, replace(joining, group=ANY))

    def _add_functions(self) -> None:
        self._comparing = False
        add = self.function
        redo = QKeySequence(QKeySequence.StandardKey.Redo).toString()  # Ctrl+Y på Windows
        self.undo_action = add("Angre", self.undo, icon="undo", key="angre", default="Ctrl+Z")
        self.redo_action = add("Gjør om", self.redo, icon="redo", key="gjor_om", default=redo)
        self.model = PatternModel(self)
        self.model.fetched.connect(self._model_fetched)
        self.model.failed.connect(self._model_failed)
        self.suggest = add(
            "Foreslå videre",
            self._suggest_changed,
            "Mens du tegner, foreslås det hvordan grensen går videre langs kanten i flybildet. «Godta forslag» godtar",
            icon="next",
            key="forslag",
            default="Shift+G",
            checkable=True,
            checked=QgsSettings().value(SUGGEST, True, type=bool),
        )
        self.learner = Learner(self)
        self.follow = add(
            "Følg siste punkt",
            self._follow_changed,
            "Mens du tegner, sentreres kartet på det nyeste punktet",
            icon="follow",
            key="folg_siste_punkt",
            default="Shift+C",
            checkable=True,
            checked=QgsSettings().value(FOLLOW, False, type=bool),
        )
        self.split = add(
            "Del flate",
            self._split_changed,
            "Tegn en linje over en flate for å dele den",
            icon="split",
            key="del",
            group=FORMED,
            pair="flater",
            default="D",
            checkable=True,
            mode=True,
        )
        self.merge = add(
            "Slå sammen flater",
            self._merge_changed,
            "Slå sammen de valgte flatene. Er bare én valgt, utvides den med naboen du klikker på",
            icon="merge",
            key="sla_sammen",
            group=FORMED,
            pair="flater",
            default="S",
            checkable=True,
            mode=True,
        )
        self.redraw = add(
            "Tegn om",
            self._redraw_changed,
            "Tegn en ny grense over den gamle. Den kan gå forbi punkter der flere grenser møtes",
            icon="redraw",
            key="tegn_om",
            group=ANY,
            default="T",
            checkable=True,
            mode=True,
        )
        self.split_boundary = add(
            "Splitt grense",
            self._cut_changed,
            "Klikk på en grense for å dele den i to. Flatene og egenskapene er de samme",
            icon="split_boundary",
            key="splitt_grense",
            default="Shift+D",
            checkable=True,
            mode=True,
            group=ANY,
            pair="grense",
        )
        self.join_boundaries = add(
            "Slå sammen grenser",
            self._join_changed,
            "Klikk der to grenser møtes ende mot ende, så blir de én",
            icon="join_boundary",
            key="sla_sammen_grenser",
            checkable=True,
            mode=True,
            group=ANY,
            pair="grense",
        )
        self.add_point = add(
            "Legg til knekkpunkt",
            self._add_point_changed,
            "Klikk på en grense for å sette inn et punkt på den",
            icon="add_point",
            key="legg_til_punkt",
            checkable=True,
            mode=True,
            group=ANY,
            pair="punkt",
        )
        self.remove_point = add(
            "Fjern knekkpunkt",
            self._remove_changed,
            "Klikk på et punkt på en grense for å fjerne det",
            icon="remove_point",
            key="fjern_punkt",
            default="Shift+N",
            checkable=True,
            mode=True,
            group=ANY,
            pair="punkt",
        )
        self.set_node = add(
            "Sett knutepunkt",
            self._set_node_changed,
            "Klikk der to grenser krysser uten knutepunkt, så deles begge der",
            icon="set_node",
            key="sett_knutepunkt",
            checkable=True,
            mode=True,
            group=ANY,
            pair="knutepunkt",
        )
        self.remove_node = add(
            "Fjern knutepunkt",
            self._remove_node_changed,
            "Klikk på et knutepunkt, så går grensene tvers over det uten å være delt",
            icon="remove_node",
            key="fjern_knutepunkt",
            checkable=True,
            mode=True,
            group=ANY,
            pair="knutepunkt",
        )
        self.loosen = add(
            "Løsne ender",
            self._loosen_changed,
            "Klikk der to grenser møtes ende mot ende, så kan endene flyttes hver for seg",
            icon="loosen",
            key="losne_ender",
            checkable=True,
            mode=True,
            group=ANY,
            pair="ender",
        )
        self.island = add(
            "Ny flate",
            self._island_changed,
            "Tegn en ny flate. Den kan gå over flere som finnes",
            icon="island",
            key="ny_flate",
            group=FORMED,
            default="F",
            checkable=True,
            mode=True,
        )
        self.boundary = add(
            "Ny grense",
            self._boundary_changed,
            "Tegn en grense der flatene ikke er dannet",
            icon="boundary",
            pair="ny grense",
            key="ny_grense",
            group=LOOSE,
            default="G",
            checkable=True,
            mode=True,
        )
        self.delete_line = add(
            "Slett grense",
            partial(self._delete_chosen, "KURVE"),
            "Slett den valgte grensen, der flatene ikke er dannet",
            icon="delete_line",
            key="slett_grense",
            group=LOOSE,
            pair="ny grense",
            repeats=False,
        )
        self.take = add(
            "Godta forslag",
            self._take_suggestion,
            "Godta forslaget som er valgt, mens det vises i kartet",
            key="godta_forslag",
            default="|",
            listed=False,
            place=self.canvas,
            group=ANY,
        )
        self.take.setEnabled(False)
        self.next_one = add(
            "Neste forslag",
            self._next_suggestion,
            "Velg det neste forslaget, når det vises flere i kartet",
            key="neste_forslag",
            default="Tab",
            listed=False,
            place=self.canvas,
            group=ANY,
        )
        self.next_one.setEnabled(False)
        self.renew = add(
            "Nye forslag",
            self._new_suggestions,
            "Vis andre forslag enn dem du har fått der linjen slutter",
            key="nye_forslag",
            default="Q",
            listed=False,
            place=self.canvas,
            group=ANY,
            shares="eldre_bilde",  # «Eldre bilde» virker bare mens «Sammenlign» vises.
        )
        self.renew.setEnabled(False)
        self.set_point = add(
            "Sett punkt",
            self._click_point,
            "Setter et punkt der pekeren er, som med venstre museknapp, mens du tegner en grense",
            key="sett_punkt",
            default="1",
            repeats=False,
            listed=False,
            place=self.canvas,
            group=ANY,
            shares="modul_filer",  # Mens det tegnes, går tallet hit i stedet for å åpne modulen.
        )
        self.step_back = add(
            "Angre mens du tegner",
            self.undo,
            "Tar bort det siste punktet eller forslaget, som Backspace. Uten en linje angres den siste endringen",
            key="angre_tegning",
            default="2",
            repeats=False,
            listed=False,
            place=self.canvas,
            group=ANY,
            shares="modul_kartlag",
        )
        for action in (self.set_point, self.step_back):
            action.setEnabled(False)
        self.canvas.mapToolSet.connect(self._number_keys_usable)
        self.workspace.actions_outdated.connect(self._number_keys_usable)
        self.workspace.comparing.connect(self._comparing_changed)
        self.new_point = add(
            "Nytt punkt",
            self._new_point_changed,
            "Sett et punkt med klassen til området, der flatene ikke er dannet",
            icon="point",
            pair="nytt punkt",
            key="nytt_punkt",
            group=LOOSE,
            default="N",
            checkable=True,
            mode=True,
        )
        self.delete_point = add(
            "Slett punkt",
            partial(self._delete_chosen, "PUNKT"),
            "Slett det valgte punktet, der flatene ikke er dannet",
            icon="delete_point",
            key="slett_punkt",
            group=LOOSE,
            pair="nytt punkt",
            repeats=False,
        )
        self.form_one = add(
            "Dann flate",
            self._form_one_changed,
            "Dann flatene rundt de valgte punktene. Er ingen valgt, dannes den du klikker i",
            icon="make_one",
            pair="flate",
            key="dann_flate",
            default="Shift+F",
            checkable=True,
            mode=True,
        )
        self.copy = add(
            "Kopier alle egenskaper fra …",
            lambda: self._copy_changed(self.copy),
            "Gi det som er valgt, alle egenskapene til en flate, grense eller et punkt du klikker på",
            icon="copy",
            key="kopier_egenskaper",
            group=ANY,
            default="Ctrl+C",
            checkable=True,
            mode=True,
        )
        self.copy_some = add(
            "Velg egenskaper å kopiere fra …",
            lambda: self._copy_changed(self.copy_some),
            "Som «Kopier alle egenskaper fra …», men du velger hvilke som skal med",
            icon="copy",
            key="kopier_utvalg",
            group=ANY,
            default="Ctrl+Shift+C",
            checkable=True,
            mode=True,
        )
        self.copy_again = add(
            "Kopier det samme igjen",
            self._copy_again,
            "Gi det som er valgt, de samme egenskapene som sist ble kopiert",
            key="kopier_igjen",
            group=ANY,
            default="Ctrl+V",
            repeats=False,
        )
        self.drawing_actions = (
            self.split,
            self.merge,
            self.redraw,
            self.remove_point,
            self.split_boundary,
            self.join_boundaries,
            self.add_point,
            self.set_node,
            self.remove_node,
            self.loosen,
            self.island,
            self.boundary,
            self.new_point,
            self.form_one,
            self.copy,
            self.copy_some,
        )
        self.delete = add(
            "Slett",
            self._delete_chosen,
            "Slett grensen eller punktet som er valgt, der flatene ikke er dannet",
            listed=False,
            key="slett",
            group=LOOSE,
            default="Del",
            repeats=False,
        )
        self.dissolve_one = add(
            "Fjern flate",
            self._dissolve_chosen,
            "Gjør de valgte flatene, eller den under pekeren, om til punkt med de samme egenskapene",
            icon="drop_one",
            pair="flate",
            key="flate_til_punkt",
            repeats=False,
        )
        self.form = add("Dann flater", self._form_or_dissolve, icon="make_all", key="dann_flater")
        self.class_actions = {
            number: add(
                f"Hurtigklasse {number}",
                partial(self.use_quick_class, number),
                key=f"klasse_{number}",
                default=f"Alt+{number}",
                repeats=False,
                listed=False,
                group=ANY,
            )
            for number in range(1, COUNT + 1)
        }
        self.fetch_class = add(
            "Hent klasse",
            self._fetch,
            "Hent klassen fra flaten under pekeren, og gi den til de valgte flatene",
            key="hent_klasse",
            group=ANY,
            default="C",
            repeats=False,
        )
        self.repeat_class = add(
            "Gjenta klasse",
            self._repeat,
            "Gi flaten samme klasse som den forrige du endret eller hentet",
            key="gjenta_klasse",
            group=ANY,
            default="V",
            repeats=False,
        )
        self.write = add(
            "Skriv streng",
            self._write_text,
            "Skriv en fritekst på flaten, grensen eller punktet, til kontrollen",
            key="streng",
            group=ANY,
            default="K",
            repeats=False,
        )
        self.edit_classes = add("Endre hurtigklasser", self._edit_quick_classes, icon="edit", group=ANY)
        order = ("", ANY, FORMED, LOOSE)
        self.functions.sort(key=lambda function: order.index(function.group))

    # Modulen

    def open(self, saved: Mapping[str, Any]) -> None:
        session, finder, layers = self.session, self.workspace.finder, self.workspace.layers
        message = self.workspace.message
        self.registration.reset(session.specification)
        self.quick.open(session.specification)
        # Klassen fra forrige fil gjelder ikke når den nye filen ikke har den.
        if self.quick.rule is None or self._last_class not in self.quick.rule.allowed:
            self._last_class = None
        self.move_tool = MoveTool(self.canvas, session, finder, layers, self._describe, lambda: self._draggable)
        self.move_tool.moved.connect(self._after_drag)
        self.move_tool.clicked.connect(self._click)
        self.move_tool.area_chosen.connect(self._choose_within)
        self.move_tool.message.connect(self._tool_message)
        self.move_tool.rejected.connect(self.surface.show_rejected)
        self.split_tool = SplitTool(self.canvas, session, finder, layers)
        self.split_tool.finished.connect(self._after_split)
        self.split_tool.previewed.connect(self._show_split)
        self.merge_tool = MergeTool(self.canvas, session, layers)
        self.merge_tool.picked.connect(self._pick_for_merge)
        self.merge_tool.merged.connect(self._after_merge)
        self.merge_tool.previewed.connect(self._show_merge)
        self.redraw_tool = RedrawTool(self.canvas, session, finder, layers)
        self.redraw_tool.finished.connect(self._after_redraw)
        self.redraw_tool.previewed.connect(self._show_redraw)
        self.remove_tool = RemovePointTool(self.canvas, session, finder, layers)
        self.remove_tool.finished.connect(self._after_redraw)
        self.remove_tool.previewed.connect(self._show_remove)
        self.cut_tool = SplitBoundaryTool(self.canvas, session, finder, layers)
        self.cut_tool.finished.connect(self._after_redraw)
        self.join_boundary_tool = JoinBoundaryTool(self.canvas, session, finder, layers)
        self.join_boundary_tool.finished.connect(self._after_redraw)
        self.add_point_tool = AddPointTool(self.canvas, session, finder, layers)
        self.add_point_tool.finished.connect(self._after_redraw)
        self.loosen_tool = LoosenTool(self.canvas, session, finder, layers)
        self.loosen_tool.finished.connect(self._after_redraw)
        self.set_node_tool = SetNodeTool(self.canvas, session, finder, layers)
        self.set_node_tool.finished.connect(self._after_redraw)
        self.remove_node_tool = RemoveNodeTool(self.canvas, session, finder, layers)
        self.remove_node_tool.finished.connect(self._after_redraw)
        self.island_tool = IslandTool(self.canvas, session, finder, layers)
        self.island_tool.finished.connect(self._after_island)
        self.island_tool.previewed.connect(self._show_island)
        self.boundary_tool = BoundaryTool(self.canvas, session, finder, layers)
        self.boundary_tool.finished.connect(self._after_loose)
        self.point_tool = PointTool(self.canvas, session, finder, layers)
        self.point_tool.finished.connect(self._after_point)
        self.form_tool = FormTool(self.canvas, session, finder, layers)
        self.form_tool.finished.connect(self._after_form_one)
        self.copy_tool = CopyTool(self.canvas, layers, self._group_at)
        self.copy_tool.picked.connect(self._copy_from)
        for tool in self._drawing_tools:
            tool.message.connect(message)
            tool.left.connect(self.stop_tool)
            if isinstance(tool, LineTool):
                tool.suggestion_changed.connect(self._suggestion_changed)
                tool.suggestion_key(lambda: key_text(self.take))
                tool.number_keys = self._number_keys
        self._use_suggestions()
        self.canvas.setMapTool(self.move_tool)

    @property
    def _drawing_tools(self) -> tuple:
        """Verktøyene som tar over kartet, når en fil er åpen."""
        tools = (
            self.split_tool,
            self.merge_tool,
            self.redraw_tool,
            self.remove_tool,
            self.cut_tool,
            self.join_boundary_tool,
            self.add_point_tool,
            self.loosen_tool,
            self.set_node_tool,
            self.remove_node_tool,
            self.island_tool,
            self.boundary_tool,
            self.point_tool,
            self.form_tool,
            self.copy_tool,
        )
        return tools if self.move_tool else ()

    def _suggest_changed(self) -> None:
        on = self.suggest.isChecked()
        QgsSettings().setValue(SUGGEST, on)
        self._use_suggestions()
        self.workspace.message.emit(
            f"Forslag er på. Ha et flybilde på, tegn som vanlig, og {self._how_to_take()} for å godta forslaget"
            if on
            else "Forslag er av"
        )
        if on and self.session is not None and not (patterns_available() and self.model.present):
            self._get_model()

    def _follow_changed(self) -> None:
        on = self.follow.isChecked()
        QgsSettings().setValue(FOLLOW, on)
        self._use_suggestions()
        self.workspace.message.emit(
            "Kartet følger nå det siste punktet du tegner" if on else "Kartet følger ikke lenger det siste punktet"
        )

    def _how_to_take(self) -> str:
        key = key_text(self.take)
        return f"trykk {key}" if key else "velg en hurtigtast til «Godta forslag»"

    def _take_suggestion(self) -> None:
        for tool in self._drawing_tools:
            if isinstance(tool, LineTool) and tool.suggesting:
                tool.take_suggestion()

    def _next_suggestion(self) -> None:
        for tool in self._drawing_tools:
            if isinstance(tool, LineTool) and tool.suggesting:
                tool.next_suggestion()

    def _suggestion_changed(self) -> None:
        # Tastene, som Tab, gjør ellers noe annet. Derfor er de bare på mens et forslag vises.
        shown = any(tool.suggesting for tool in self._drawing_tools if isinstance(tool, LineTool))
        self.take.setEnabled(shown)
        self.next_one.setEnabled(shown)
        renewable = not self._comparing and any(
            tool.renewable for tool in self._drawing_tools if isinstance(tool, LineTool)
        )
        self.renew.setEnabled(renewable)
        self.workspace.renewing.emit(renewable)

    def _number_keys_usable(self, *_) -> None:
        # Talltastene kan være opptatt av kartlagene.
        usable = isinstance(self.canvas.mapTool(), LineTool) and not self.workspace.layer_keys
        self.set_point.setEnabled(usable)
        self.step_back.setEnabled(usable)

    def _number_keys(self) -> list:
        return [
            (action.shortcut(), action.trigger)
            for action in (self.set_point, self.step_back)
            if action.isEnabled() and not action.shortcut().isEmpty()
        ]

    def _click_point(self) -> None:
        tool = self.canvas.mapTool()
        if isinstance(tool, LineTool):
            tool.click_at_pointer()

    def _comparing_changed(self, on: bool) -> None:
        self._comparing = on
        self._suggestion_changed()

    def _new_suggestions(self) -> None:
        for tool in self._drawing_tools:
            if isinstance(tool, LineTool) and tool.renewable:
                tool.new_suggestions()

    def _get_model(self) -> None:
        """Hent bildemodellen, når brukeren sier ja til det. Forslagene virker også uten."""
        if not patterns_available():
            self.workspace.message.emit(
                "Forslag er på, uten bildemodellen. Den trenger onnxruntime, se «Dokumentasjon»"
            )
        elif self.model.fetching:
            self.workspace.message.emit("Bildemodellen hentes …")
        elif self._may_fetch():
            self.workspace.message.emit("Henter bildemodellen …")
            self.model.fetch()

    def _may_fetch(self) -> bool:
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self.parent(),
            "Hent bildemodellen?",
            f"Modellen DINOv2 small fra Meta ({MEGABYTES} MB, lisens Apache 2.0) hentes fra huggingface.co og "
            "lagres på maskinen. Den går på denne maskinen, og ingen bilder eller data sendes ut.",
            buttons.Yes | buttons.No,
        )
        return answer == buttons.Yes

    def _model_fetched(self) -> None:
        self._use_suggestions()
        self.workspace.message.emit("Bildemodellen er hentet og brukes i forslagene")

    def _model_failed(self, text: str) -> None:
        self.workspace.message.emit(text)

    def _use_suggestions(self) -> None:
        for tool in self._drawing_tools:
            if isinstance(tool, LineTool):
                tool.follow = self.follow.isChecked()
                tool.suggest = self.suggest.isChecked()
                tool.learner = self.learner
                tool.model = self.model if self.model.present and patterns_available() else None
                tool.propose()

    def close(self) -> None:
        self.model.dispose()
        self.learner.dispose()
        for tool in (self.move_tool, *self._drawing_tools):
            self.canvas.unsetMapTool(tool)
            tool.dispose()
        self.move_tool = None
        self.split_tool = self.merge_tool = self.redraw_tool = self.island_tool = None
        self.boundary_tool = self.point_tool = self.form_tool = self.copy_tool = None
        self.remove_tool = None
        self.cut_tool = self.join_boundary_tool = self.add_point_tool = self.loosen_tool = None
        self.set_node_tool = self.remove_node_tool = None
        self._copied = None
        self._incomplete = False
        self.workspace.pointer = None
        self.show_surface()

    def cleared(self) -> None:
        self._last_class = None
        self.registration.reset(None)
        self._registration_changed()
        self.quick.open(None)

    def refresh(self, hidden: bool) -> None:
        session, layers = self.session, self.workspace.layers
        surfaces = session is not None and layers.surfaces.featureCount() > 0
        points = session is not None and layers.points.featureCount() > 0
        loose = session is not None and (points or not surfaces or self._incomplete)
        for action in (self.boundary, self.new_point, self.delete, self.delete_line, self.delete_point):
            action.setVisible(loose)
        self.form_one.setVisible(points)
        self.dissolve_one.setVisible(surfaces)
        for action in (self.split, self.merge, self.island):
            action.setVisible(surfaces or not loose)
        self._forming = "make_all" if loose else "drop_all"
        self._show_form_icon()
        self.form.setText("Dann flater" if loose else "Fjern flater")
        self.form.setIconText(f" {self.form.text()}")
        self.form.setToolTip(
            "Dann en flate rundt hvert punkt" if loose else "Gjør flatene om til punkt med de samme egenskapene"
        )
        # Ingen skal endre noe de ikke ser.
        for action, on in (
            (self.redraw, session is not None),
            (self.remove_point, session is not None),
            (self.split_boundary, session is not None),
            (self.join_boundaries, session is not None),
            (self.add_point, session is not None),
            (self.loosen, session is not None),
            (self.set_node, session is not None),
            (self.remove_node, session is not None),
            (self.delete_line, loose),
            (self.delete_point, loose),
            (self.split, surfaces),
            (self.merge, surfaces),
            (self.island, surfaces),
            (self.boundary, loose),
            (self.new_point, loose),
            (self.form_one, points),
            (self.dissolve_one, surfaces),
            (self.delete, loose),
            (self.form, points or surfaces),
            (self.undo_action, session is not None and session.can_undo),
            (self.redo_action, session is not None and session.can_redo),
            (self.fetch_class, True),
            (self.repeat_class, True),
            (self.write, True),
            (self.copy, session is not None),
            (self.copy_some, session is not None),
            (self.copy_again, session is not None),
            *((action, not self.workspace.layer_keys) for action in self.class_actions.values()),
        ):
            action.setEnabled(on and not hidden)
        self.quick.setEnabled(not hidden)
        if self.move_tool:
            self.move_tool.locked = hidden

    def _show_form_icon(self) -> None:
        if self._theme:
            self.form.setIcon(icon(self._forming, self._theme))

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._show_form_icon()
        self.registration_fold.set_icons(icon("skip", theme, 16), icon("next", theme, 16))

    # Angre

    def undo(self) -> None:
        self.surface.commit()
        for tool in (self.split_tool, self.redraw_tool, self.island_tool, self.boundary_tool):
            if tool and tool.drawing:
                tool.remove_last()
                return
        if self.session and self.session.can_undo:
            self._change(self.session.undo, "Angret")

    def redo(self) -> None:
        self.surface.commit()
        if self.session and self.session.can_redo:
            self._change(self.session.redo, "Gjort om")

    def _change(self, action, message: str) -> None:
        self.move_tool.cancel()
        self.split_tool.cancel()
        self.merge_tool.cancel()
        self.redraw_tool.cancel()
        self.remove_tool.cancel()
        self.cut_tool.cancel()
        self.island_tool.cancel()
        self.boundary_tool.cancel()
        self.form_tool.cancel()
        before = self.session.document
        action()
        self.workspace.edited.emit(before)
        self.workspace.message.emit(message)

    # Verktøyene

    @property
    def drawing(self) -> bool:
        tools = (self.split_tool, self.redraw_tool, self.island_tool, self.boundary_tool)
        return self.move_tool.dragging or any(tool.drawing for tool in tools)

    def keep_drawing(self) -> None:
        """La verktøyet stå på når kartet går videre, så brukeren kan tegne på det neste stedet med en gang."""
        tool = self.canvas.mapTool()
        if not isinstance(tool, LineTool) or tool.drawing:
            self.stop_tool()

    def stop_tool(self) -> None:
        """Gå tilbake til å flytte punkt."""
        self.release_tools()
        self._choose_class(None)
        self._drawn = None
        self.canvas.setMapTool(self.move_tool)
        self.show_surface()
        self.workspace.message.emit("")

    def release_tools(self) -> None:
        self._release()

    def _release(self, used: QAction | None = None) -> None:
        """Slå av knappene til de andre verktøyene."""
        self.workspace.tool_changed.emit()
        for action in self.drawing_actions:
            if action is not used:
                action.setChecked(False)
        self._show_class()

    def click(self, place: QgsPointXY, adding: bool) -> bool:
        if self.canvas.mapTool() is not self.move_tool or self.drawing:
            return False
        self._click(place, adding)
        return True

    def _tool_message(self, text: str) -> None:
        self.workspace.message.emit(text)
        if not self.move_tool.dragging:
            self.show_surface()

    def _after_move(self, result) -> None:
        text = self._describe(result)
        self.workspace.edited.emit(self.session.previous)
        self.workspace.message.emit(text)

    def _after_drag(self, result) -> None:
        """Velg grensen punktet står på nå, så det kan dras videre. Den nye delen kan ha blitt en egen grense."""
        self._after_move(result)
        place = self.move_tool.dropped
        found = self.workspace.finder.nearest(place.y(), place.x(), REACH * self.canvas.mapUnitsPerPixel())
        if self.workspace.curve is None or found is None:
            return
        by_serial = self.session.document.by_serial
        serial, index = found
        if by_serial[serial].coordinates[index] not in by_serial[self.workspace.curve].coordinates:
            self.workspace.choose_curve(serial)
            self.show_surface()

    def _describe(self, result: ToolRun) -> str:
        """Arealet før og etter for flatene som endres, merknadene og meldingene fra verktøyet."""
        parts, changes = [], []
        for index in sorted(result.affected or ()):
            before = self.workspace.layers.areas.get(index)
            if before is not None and (after := surface_area(result.document, result.document.groups[index])) != before:
                group = result.document.groups[index]
                parts.append(f"Flate {group.serial}: fra {area_text(before)} til {area_text(after)}")
                changes.append((group.serial, object_value(group, "ARTYPE") or "", before, after))
        problems = [*result.changed.rules, *result.changed.findings]
        parts += map(str, problems)
        self.surface.show_change(changes, [problem.message for problem in problems])
        return ". ".join([*parts, *result.messages])

    def _split_changed(self) -> None:
        if not self.split.isChecked():
            self.stop_tool()
            return
        self._release(self.split)
        self._drawn = None
        self.split_tool.start()

    def _show_split(self, result: ToolResult | None) -> None:
        """Arealet av delene mens linjen tegnes, og hvilke merknader de ville fått."""
        if result is None:
            self.show_surface()
            return
        document = result.document
        parts = self._parts(document, self.split_tool.surface)
        areas = [surface_area(document, part) for part in parts]
        self.surface.show_split(areas, self._remarks_for(document, parts))
        given = f", og den minste blir {self.quick.name(self.new_class)}" if self.new_class else ""
        self.workspace.message.emit(f"Delene blir {_and(map(area_text, areas))}{given}. Høyreklikk eller Enter deler flaten")

    def _parts(self, document: Document, index: int) -> list[Group]:
        """Flaten med dette gruppenummeret og de nye flatene, slik de blir."""
        first = len(self.session.document.groups) - 1
        new = [group for group in document.groups[first:] if group.name == "FLATE"]
        return [document.groups[index], *new]

    def _after_split(self, result: ToolRun) -> None:
        before = self.session.previous
        self.workspace.edited.emit(before)
        new = [i for i in range(len(before.groups) - 1, len(result.document.groups)) if i in self.workspace.layers.areas]
        divided = self.split_tool.surface
        parts = [divided, *new]
        text = f"Flate {result.document.groups[divided].serial} er delt i "
        text += _and(area_text(self.workspace.layers.areas[i]) for i in parts)
        # Den minste delen er oftest den som skal få nye egenskaper.
        self._finish_new(new[-1], text, "Den minste", result)

    def _merge_changed(self) -> None:
        if not self.merge.isChecked():
            self.stop_tool()
            return
        if len(chosen := self._chosen_surfaces()) > 1:
            self.stop_tool()
            self._merge_chosen(chosen)
            return
        self._release(self.merge)
        self._choose_class(None)
        document, pointed = self.session.document, None
        if self.workspace.pointer:
            pointed = self.workspace.layers.surface_at(self.workspace.pointer)
        kept = self.workspace.selected
        if pointed is not None and (kept is None or pointed not in neighbours(document, document.groups[kept])):
            kept = pointed
        self._pick_for_merge(kept)

    def _chosen_surfaces(self) -> list[int]:
        """Gruppenumrene til flatene som er valgt, i rekkefølgen de ble valgt."""
        return [index for index in self.workspace.chosen if index in self.workspace.layers.areas]

    def _merge_chosen(self, indexes: list[int]) -> None:
        """Slå sammen de valgte flatene. Den første beholder egenskapene sine."""
        document = self.session.document
        kept, *others = (document.groups[index].serial for index in indexes)
        try:
            order = merge_order(document, kept, others)
            result = self.session.run("slå-sammen", *({"flate": kept, "med": other} for other in order))
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke slått sammen. {reason(error)}")
            return
        self.workspace.edited.emit(self.session.previous)
        self.workspace.select(indexes[0])
        self.show_surface()
        area = area_text(self.workspace.layers.areas[indexes[0]])
        text = f"{len(indexes)} flater er slått sammen til flate {kept}, som nå er {area}. "
        text += "Den har egenskapene til flaten du valgte først"
        lost = [message for message in result.messages if "«" in message]
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.workspace.message.emit(". ".join([text, *lost, *findings]))

    def _pick_for_merge(self, index: int | None) -> None:
        """Velg flaten som skal utvides. Er pekeren over en nabo, vises resultatet med en gang."""
        if index != self.workspace.selected:
            self.workspace.select(index)
        self.merge_tool.begin(index, self.workspace.pointer)
        self.show_surface()

    def _show_merge(self, document: Document | None) -> None:
        """Flaten slik den blir når naboen under pekeren er med."""
        if document is None:
            self.show_surface()
            return
        surface = document.groups[self.workspace.selected]
        kind = object_value(surface, "ARTYPE") or ""
        area = surface_area(document, surface)
        self.surface.show_merge(area, area_type(kind), self._remarks_for(document, [surface]))
        self.workspace.message.emit(f"Flaten blir {area_text(area)}. Klikk for å slå sammen")

    def _after_merge(self, result: ToolRun) -> None:
        self.workspace.edited.emit(self.session.previous)
        self.stop_tool()
        text = f"{result.messages[0]}, som nå er {area_text(self.workspace.layers.areas[self.workspace.selected])}"
        text = ". ".join([text, *result.messages[2:]])
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.workspace.message.emit(". ".join([text, *findings]))

    def _redraw_changed(self) -> None:
        if not self.redraw.isChecked():
            self.stop_tool()
            return
        self._release(self.redraw)
        self._choose_class(None)
        self.redraw_tool.start()

    def _show_redraw(self, result: ToolRun | None) -> None:
        """Arealene mens den nye grensen tegnes."""
        if result is None:
            self.show_surface()
            return
        action = "forlenger" if extends(result) else "tegner om"
        self.workspace.message.emit(f"Høyreklikk eller Enter {action} grensen. {self._describe(result)}")

    def _after_redraw(self, result: ToolRun) -> None:
        """Verktøyet er fortsatt på, for det er ofte flere grenser som skal rettes."""
        self._after_move(result)
        self.show_surface()

    def _remove_changed(self) -> None:
        if not self.remove_point.isChecked():
            self.stop_tool()
            return
        self._release(self.remove_point)
        self._choose_class(None)
        self.remove_tool.start()

    def _show_remove(self, result: ToolRun | None) -> None:
        """Arealene uten punktet under pekeren."""
        if result is None:
            self.show_surface()
            return
        self.workspace.message.emit(f"Klikk for å fjerne punktet. {self._describe(result)}")

    def _cut_changed(self) -> None:
        if not self.split_boundary.isChecked():
            self.stop_tool()
            return
        self._release(self.split_boundary)
        self._choose_class(None)
        self.cut_tool.start()

    def _join_changed(self) -> None:
        self._click_tool_changed(self.join_boundaries, self.join_boundary_tool)

    def _add_point_changed(self) -> None:
        self._click_tool_changed(self.add_point, self.add_point_tool)

    def _set_node_changed(self) -> None:
        self._click_tool_changed(self.set_node, self.set_node_tool)

    def _remove_node_changed(self) -> None:
        self._click_tool_changed(self.remove_node, self.remove_node_tool)

    def _loosen_changed(self) -> None:
        self._click_tool_changed(self.loosen, self.loosen_tool)

    def _click_tool_changed(self, action: QAction, tool: SplitBoundaryTool | None) -> None:
        if not action.isChecked():
            self.stop_tool()
            return
        self._release(action)
        action.setChecked(True)  # Å slippe de andre verktøyene kan slå av dette også.
        self._choose_class(None)
        tool.start()

    def _island_changed(self) -> None:
        if not self.island.isChecked():
            self.stop_tool()
            return
        self._release(self.island)
        self._drawn = None
        self.island_tool.start()

    def _show_island(self, result: ToolResult | None) -> None:
        """Arealet av den nye flaten, og hva som er igjen av de andre, mens den tegnes."""
        if result is None:
            self.show_surface()
            return
        document, old = result.document, self.session.document
        *_, new, _ = document.groups  # den nye flaten står sist, foran .SLUTT
        changed = [
            (index, group)
            for index, (before, group) in enumerate(zip(old.groups[:-1], document.groups))
            if group is not before and index in self.workspace.layers.areas
        ]
        changes = [
            (group.serial, object_value(group, "ARTYPE") or "", self.workspace.layers.areas[index], surface_area(document, group))
            for index, group in changed
        ]
        changes = [change for change in changes if change[2] != change[3]]
        extra = [group for group in document.groups[len(old.groups) - 1 : -1] if group.name == "FLATE"]
        area = surface_area(document, new)
        remarks = self._remarks_for(document, [*(group for _, group in changed), *extra])
        self.surface.show_island(area, changes, remarks)
        given = f", og blir {self.quick.name(self.new_class)}" if self.new_class else ""
        self.workspace.message.emit(f"Den nye flaten er på {area_text(area)}{given}. Høyreklikk eller Enter lager den")

    def _after_island(self, result: ToolRun) -> None:
        self.workspace.edited.emit(self.session.previous)
        new = max(self.workspace.layers.areas)
        text = f"{result.messages[0]} er på {area_text(self.workspace.layers.areas[new])}"
        self._finish_new(new, ". ".join([text, *result.messages[2:]]), "Den", result)

    def _finish_new(self, new: int, text: str, which: str, result: ToolRun) -> None:
        """Velg den nye flaten. Verktøyet er fortsatt på, for det er ofte flere som skal tegnes."""
        self.workspace.select(new)
        self._drawn = new
        self.show_surface()
        if self.new_class:
            text = f"{text}. {which} ble {self.quick.name(self.new_class)}"
        else:
            text = f"{text}. {which} er valgt, så hurtigklassene gjelder den"
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.workspace.message.emit(". ".join([text, *findings]))

    def _remarks_for(self, document: Document, surfaces: list[Group]) -> list[str]:
        specification = self.session.specification
        if not specification:
            return []
        found = [p.message for surface in surfaces for p in specification.check_group(document, surface)]
        return list(dict.fromkeys(found))

    # Data uten flater

    def _boundary_changed(self) -> None:
        if not self.boundary.isChecked():
            self.stop_tool()
            return
        self._release(self.boundary)
        self._choose_class(None)
        self.boundary_tool.start()

    def _new_point_changed(self) -> None:
        if not self.new_point.isChecked():
            self.stop_tool()
            return
        self._release(self.new_point)
        self._drawn = None
        self.workspace.select(None)
        self.point_tool.start()
        self.point_tool.point_at(self.workspace.pointer)
        # Det neste punktet har ofte samme klasse som det forrige.
        if self._last_class and not self.new_class:
            self._choose_class(self._last_class)

    def _pointer_left(self) -> None:
        if self.point_tool:
            self.point_tool.point_at(None)

    def _after_loose(self, result: ToolRun) -> None:
        self.workspace.edited.emit(self.session.previous)
        self.workspace.message.emit(". ".join(result.messages))

    def _after_point(self, result: ToolRun) -> None:
        self._after_loose(result)
        self.workspace.select(len(self.session.document.groups) - 2)  # det nye punktet står rett foran .SLUTT
        self.show_surface()

    def _form_one_changed(self) -> None:
        if not self.form_one.isChecked():
            self.stop_tool()
            return
        document = self.session.document
        points = [document.groups[index] for index in self.workspace.chosen if is_area_point(document.groups[index])]
        if points:
            self.stop_tool()
            self._form_chosen(points)
            return
        self._release(self.form_one)
        self._choose_class(None)
        self.form_tool.start()

    def _after_form_one(self, result: ToolRun) -> None:
        """Velg flaten, så hurtigklassene gjelder den. Verktøyet er fortsatt på."""
        before = self.session.previous
        serial = int(result.messages[0].split()[1])
        self.workspace.edited.emit(before)
        if not self.form_one.isEnabled():  # Det var det siste punktet. Før meldingen, for dette tømmer den.
            self.stop_tool()
        index = next(i for i, group in enumerate(result.document.groups) if group.serial == serial)
        self.workspace.select(index)
        self.show_surface()
        findings = map(str, (*result.new.rules, *result.new.findings))
        text = f"{result.messages[0]}, på {area_text(self.workspace.layers.areas[index])}"
        self.workspace.message.emit(". ".join([text, *result.messages[1:], *findings]))

    def _form_chosen(self, points: list[Group]) -> None:
        """Dann flatene rundt de valgte punktene, i ett steg. Kan en av dem ikke dannes, skjer ingenting."""
        steps = [{"sted": list(self.session.document.to_world(point.coordinates[0]))} for point in points]
        try:
            result = self.session.run("dann-flate", *steps)
        except FAILURES as error:
            self.workspace.message.emit(f"Ingen flater dannet. {reason(error)}")
            return
        self.workspace.edited.emit(self.session.previous)
        serials = [point.serial for point in points]
        self.workspace.choose([i for i, group in enumerate(result.document.groups) if group.serial in serials])
        self.show_surface()
        which = f"Flate {serials[0]} er dannet" if len(serials) == 1 else f"{len(serials)} flater er dannet"
        cut = [message for message in result.messages if "delt" in message]
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.workspace.message.emit(". ".join([which, *cut, *findings]))

    def _dissolve_chosen(self) -> None:
        if not self.session or self._busy():
            return
        areas = self.workspace.layers.areas
        indexes = [index for index in self.workspace.chosen if index in areas]
        if not indexes and self.workspace.pointer:
            found = self.workspace.layers.surface_at(self.workspace.pointer)
            indexes = [] if found is None else [found]
        serials = [self.session.document.groups[index].serial for index in indexes]
        try:
            result = self.session.run("fjern-flate", {"flate": serials})
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke gjort om. {reason(error)}")
            return
        self._after_loose(result)
        # Punktene står igjen som utvalget, så det kan gjøres mer med dem.
        self.workspace.choose(indexes)
        self.show_surface()

    def _delete_chosen(self, kind: str = "") -> None:
        """Slett det som er valgt. Med ``kind`` bare grensene (KURVE) eller bare punktene (PUNKT)."""
        if not self.session or self._busy():
            return
        document = self.session.document
        serials = [group.serial for group in self._in_menu]
        if kind:
            # «Slett grense» tar grensene i utvalget også når flater er valgt sammen med dem.
            serials = [document.groups[i].serial for i in self.workspace.chosen] + self.workspace.curves
            names = CURVES if kind == "KURVE" else {"PUNKT"}
            serials = [serial for serial in serials if document.by_serial[serial].name in names]
            if not serials:
                what = "grensen" if kind == "KURVE" else "punktet"
                self.workspace.message.emit(f"Velg {what} du vil slette først")
                return
        if not serials:
            self.workspace.message.emit("Velg en grense eller et punkt først. Flater slås sammen med «Slå sammen flater»")
            return
        try:
            result = self.session.run("slett", {"objekt": serials})
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke slettet. {reason(error)}")
            return
        self.workspace.select(None)
        self._after_loose(result)

    def _form_or_dissolve(self) -> None:
        """Dann flater når det er punkt igjen, og ellers gjør flatene om til punkt."""
        if not self.session:
            return
        self.stop_tool()
        forming = self.workspace.layers.points.featureCount() > 0
        self.parent().setCursor(Qt.CursorShape.WaitCursor)
        try:
            result = self.session.run("dann-flater" if forming else "fjern-flater", {})
        except FAILURES as error:
            self.workspace.message.emit(f"{'Ingen flater dannet' if forming else 'Ikke fjernet'}. {reason(error)}")
            return
        finally:
            self.parent().unsetCursor()
        self._incomplete = bool(result.places)
        self.workspace.edited.emit(self.session.previous)
        messages = result.messages[: len(result.messages) - len(result.places)]
        if result.places:
            self.workspace.faults_wanted.emit()
            count = len(result.places)
            messages += (f"{count} {'sted' if count == 1 else 'steder'} må rettes, se «Topologi»",)
        self.workspace.message.emit(". ".join(messages))

    # Det som er valgt

    def _boundary_at(self, point: QgsPointXY) -> int | None:
        """Grensen rett under pekeren, også når den hører til en flate."""
        near = self.workspace.layers.curves_near(point, ON_LINE * self.canvas.mapUnitsPerPixel())
        return min(near, key=lambda serial: near[serial].closestSegmentWithContext(point)[0], default=None)

    def _loose_curve_at(self, point: QgsPointXY) -> int | None:
        """Grensen på dette stedet, når den ikke hører til en flate."""
        used = self.session.document.surfaces_by_curve
        near = self.workspace.layers.curves_near(point, REACH * self.canvas.mapUnitsPerPixel())
        loose = {serial: curve for serial, curve in near.items() if serial not in used}
        return min(loose, key=lambda serial: loose[serial].closestSegmentWithContext(point)[0], default=None)

    def _object_at(self, point: QgsPointXY, others: bool = False) -> int | None:
        """Gruppenummeret til punktet med symbolene på dette stedet, eller til flaten.

        Med ``others`` er også punkt uten arealtype med. De har ingen klasse å hente eller sette.
        """
        millimetre = self.canvas.mapUnitsPerPixel() * self.canvas.mapSettings().outputDpi() / 25.4
        found = self.workspace.layers.area_point_at(point, millimetre)
        if found is None and others:
            found = self.workspace.layers.other_point_at(point, millimetre)
        return self.workspace.layers.surface_at(point) if found is None else found

    def _at(self, point: QgsPointXY) -> tuple[int | None, int | None]:
        """Gruppenummeret til flaten eller punktet på dette stedet, eller serienummeret til grensen."""
        index, curve = self._object_at(point, others=True), None
        if index is None or index in self.workspace.layers.areas:
            curve = self._boundary_at(point)
            if curve is None and index is None:
                curve = self._loose_curve_at(point)
        return (index, None) if curve is None else (None, curve)

    def _group_at(self, point: QgsPointXY) -> tuple[Group, QgsGeometry] | None:
        """Gruppen et klikk på dette stedet ville valgt, og formen i kartet."""
        index, curve = self._at(point)
        document, layers = self.session.document, self.workspace.layers
        if curve is not None:
            near = layers.curves_near(point, REACH * self.canvas.mapUnitsPerPixel())
            return document.by_serial[curve], near[curve]
        return None if index is None else (document.groups[index], layers.outline(index))

    def _click(self, point: QgsPointXY | None, adding: bool) -> None:
        if point is None and self.workspace.layer_keys:  # Esc
            self.workspace.layer_keys_ended.emit()
            return
        if self.workspace.hidden:
            return
        index, curve = self._at(point) if point else (None, None)
        chosen, curves = self.workspace.chosen, self.workspace.curves
        if not adding:
            self.workspace.select(index)
            if curve is not None:
                self.workspace.choose_curve(curve)
                self.workspace.message.emit(f"Grense {curve} er valgt. Dra i et punkt på den for å flytte det")
        elif curve is not None:
            self.workspace.choose(chosen, _toggled(curves, curve))
        elif index is not None:
            self.workspace.choose(_toggled(chosen, index), curves)
        self.show_surface()

    def _choose_within(self, area: QgsGeometry) -> None:
        """Legg det som overlapper området til det som er valgt."""
        found, lines = self.workspace.layers.objects_within(area)
        chosen, curves = self.workspace.chosen, self.workspace.curves
        new, new_lines = sorted(set(found) - set(chosen)), sorted(set(lines) - set(curves))
        if new or new_lines:
            self.workspace.choose([*chosen, *new], [*curves, *new_lines])
        self.show_surface()
        parts = [f"{len(self.workspace.chosen)} flater og punkt"] if self.workspace.chosen else []
        parts += [f"{len(self.workspace.curves)} grenser"] if self.workspace.curves else []
        self.workspace.message.emit(f"Valgt: {_and(parts)}" if found or lines else "Fant ingenting i området")

    def _chosen_changed(self) -> None:
        """Vis egenskapene til det som er valgt, der de kan endres."""
        indexes = self.workspace.chosen
        found = [self._editable(index) for index in indexes]
        rule = found[0][0] if found else None
        if any(other is not rule for other, _ in found):
            rule = None
        if rule:
            self.surface.editor.edit(rule, self.session.specification.codes, [values for _, values in found])
        elif any(not self._is_other(index) for index in indexes):
            which = "flaten" if len(indexes) == 1 else "disse flatene samlet"
            self.workspace.message.emit(f"Klassen til {which} kan ikke endres her")
        if self.workspace.selected is None and self.merge.isChecked():
            self.stop_tool()
        self._editing = rule is not None
        self._show_details()

    def _is_other(self, index: int) -> bool:
        """Om gruppen er et punkt uten arealtype."""
        group = self.session.document.groups[index]
        return is_point(group) and not is_area_point(group)

    @property
    def _in_menu(self) -> list[Group]:
        """Objektene egenskapene i menyen gjelder: flatene og punktene som er valgt, ellers grensene."""
        if not self.session:
            return []
        document = self.session.document
        if self.workspace.chosen:
            return [document.groups[index] for index in self.workspace.chosen]
        return [document.by_serial[serial] for serial in self.workspace.curves]

    @property
    def _draggable(self) -> list[Group]:
        """Det som kan dras i. Av grensene bare én valgt alene, ellers er det lett å dra i en ved et uhell."""
        return [] if len(self.workspace.curves) > 1 and not self.workspace.chosen else self._in_menu

    def _editable(self, index: int) -> tuple[AllowedCombinations | None, list[str | None]]:
        """Regelen for lovlige valg og verdiene nå, None der en mangler. Uten regel når en står flere ganger."""
        group, specification = self.session.document.groups[index], self.session.specification
        rule = specification.combinations_for(group) if specification else None
        values = [object_value(group, name) for name in rule.properties] if rule else []
        several = any(len(group.values(name)) > 1 for name in rule.properties) if rule else False
        return (None, []) if several else (rule, values)

    def show_surface(self) -> None:
        """Vis den valgte flaten i panelet, og ellers den under pekeren."""
        point = self.workspace.pointer
        if self.workspace.hidden:
            self.surface.clear(self.workspace.hidden)
            return
        if self.move_tool and self.move_tool.dragging:
            return  # Panelet viser arealet før og etter så lenge punktet dras.
        if any(tool and tool.valid for tool in (self.split_tool, self.merge_tool, self.redraw_tool, self.island_tool)):
            return  # Panelet viser arealet slik det blir.
        if len(self.workspace.chosen) + len(self.workspace.curves) > 1:
            areas = [self.workspace.layers.areas[index] for index in self.workspace.chosen if index in self.workspace.layers.areas]
            with_remarks = sum(index in self.workspace.layers.remarks for index in self.workspace.chosen)
            self.surface.show_selection(
                len(self.workspace.chosen), sum(areas) if areas else None, with_remarks, self._editing, len(self.workspace.curves)
            )
            return
        if self.workspace.curve is not None:
            kind = object_value(self.session.document.by_serial[self.workspace.curve], "ARAVGRTYPE") or ""
            codes = self.session.specification.codes if self.session.specification else {}
            self.surface.show_object(f"Grense {self.workspace.curve}", coded(kind, codes.get("ARAVGRTYPE", {}).get(kind)) or "Grense")
            return
        index = self.workspace.selected
        if index is None and self.workspace.layers and point:
            index = self._object_at(point, others=True)
        if index is None:
            self.surface.clear()
            return
        group = self.session.document.groups[index]
        values = {key: object_value(group, key) or "" for key in ("ARTYPE", *PROPERTIES)}
        remarks = [problem.message for problem in self.workspace.layers.remarks.get(index, ())]
        area, formed = self.workspace.layers.areas.get(index), group.name == "FLATE"
        codes = self.session.specification.codes if self.session.specification else {}
        text = ("", "")
        if definition := self._free_text:
            text = self._title_of(definition.property), self._text_of(group)
        if self._is_other(index) and not (self._editing and index == self.workspace.selected):
            kind = object_value(group, "OBJTYPE") or "Uten objekttype"
            self.surface.show_object(f"{group.name.capitalize()} {group.serial}", kind, text)
            return
        self.surface.show_surface(group.serial, values, area, remarks, self._editing, formed, text, codes)

    # Egenskapene

    def _show_details(self) -> None:
        """Vis resten av egenskapene til det som er valgt, og gi dem plass. De valgfrie står nederst."""
        groups = self._in_menu
        specification = self.session.specification if self.session else None
        key = tuple(group.serial for group in groups)
        for editor, properties in (
            (self.surface.details, required_properties),
            (self.surface.optional.details, optional_properties),
        ):
            kinds = {properties(specification, group) for group in groups}
            names = kinds.pop() if len(kinds) == 1 else ()
            values = [[_detail(group, name) for name in names] for group in groups] if names else []
            editor.edit(specification, names, key, values)
        self._show_texts()
        self._show_others(groups, specification)
        selected = self.workspace.selected
        bare = selected is not None and self._is_other(selected) and not self._editing
        self.surface.set_editing(self._editing, bare or bool(self.workspace.curves and not self.workspace.chosen))

    def _show_others(self, groups: list[Group], specification: Specification | None) -> None:
        """Vis det filen har i tillegg til menyen, så ingen egenskaper på gruppen er skjult."""
        menu = {*self.surface.details.fields, *self.surface.optional.details.fields}
        if self._editing:
            menu |= self.surface.editor.choices.keys()
        menu |= {self._free_text.property} if self._free_text else set()
        which = f" i .{groups[0].name} {groups[0].serial}" if len(groups) == 1 else ""
        self.surface.others.edit(
            f"Andre egenskaper{which}",
            specification.codes if specification else {},
            tuple(group.serial for group in groups),
            [other_properties(group, menu) for group in groups],
        )

    def _change_other(self, name: str, text: str) -> None:
        """Gi det som er valgt en ny verdi for en egenskap som ikke er i menyen."""
        specification, value = self.session.specification, text.strip()
        groups = [group for group in self._in_menu if name in other_properties(group, ())]
        codes = specification.codes.get(leaf(name.partition("#")[0]), {}) if specification else {}
        if self._run_detail("rediger", groups, name, value, coded(value, codes.get(value))):
            if name == "OBJTYPE" and specification and value not in specification.required:
                shown = self.parent().statusBar().currentMessage()
                self.workspace.message.emit(f"{shown}. {specification.name} har ingen regler for {value}")

    def _add_property(self, name: str, text: str) -> None:
        """Legg til en egenskap med navnet brukeren har skrevet."""
        before = self.session.document
        try:
            self.session.run("ny-egenskap", {"objekt": [group.serial for group in self._in_menu], "navn": name, "verdi": text})
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke lagt til. {reason(error)}")
            return
        self.surface.others.new.clear()
        new = [group for group in self._in_menu if group is not before.by_serial.get(group.serial)]
        self.workspace.edited.emit(before)
        self.canvas.setFocus()
        self.workspace.message.emit(f"{_which(new)} har fått egenskapen {name.strip().lstrip('.').upper()} {text.strip()}")

    def _change_detail(self, name: str, text: str) -> None:
        """Gi det som er valgt en ny verdi for én av egenskapene under klassen."""
        specification = self.session.specification
        try:
            value = parsed(specification, name, text)
        except SosiError as error:
            self._show_details()
            self.workspace.message.emit(f"Ikke endret. {reason(error)}")
            return
        said = coded(value, specification.codes[leaf(name)][value]) if kind_of(specification, name) == CODE else text.strip()
        self._run_detail("påkrevd", self._in_menu, name, value, said)

    def _run_detail(self, tool: str, groups: list[Group], name: str, value: str, said: str) -> bool:
        """Sett én egenskap med verktøyet, og si hva som er endret. False når ingenting ble det."""
        before = self.session.document
        try:
            self.session.run(tool, {"objekt": [group.serial for group in groups], "sett": [f"{name}={value}"]})
        except FAILURES as error:
            self._show_details()
            self.workspace.message.emit(f"Ikke endret. {reason(error)}")
            return False
        if self.session.document is before:
            self._show_details()
            return False
        self.workspace.edited.emit(before)
        self.workspace.message.emit(f"{_which(groups)} er endret: {leaf(name).replace('#', ' ').capitalize()} {said or 'er fjernet'}")
        return True

    def change_properties(self, values: list[dict[str, str]], indexes: list[int] | None = None) -> None:
        """Gi hver flate sine nye verdier, i ett steg som kan angres. Uten ``indexes`` gjelder det de valgte."""
        indexes = self.workspace.chosen if indexes is None else indexes
        together: dict[tuple[tuple[str, str], ...], list[int]] = {}
        for index, new in zip(indexes, values):
            if new:
                together.setdefault(tuple(new.items()), []).append(self.session.document.groups[index].serial)
        steps = [
            {"objekt": serials, "sett": [f"{name}={value}" for name, value in new]}
            for new, serials in together.items()
        ]
        try:
            result = self.session.run("endre", *steps)
        except FAILURES as error:
            self.workspace.choose(self.workspace.chosen)
            self.workspace.message.emit(f"Ikke endret. {error}")
            return
        self.workspace.edited.emit(self.session.previous)
        # Lister som er endret på flere flater kan ha gitt dem ulike klasser, og da er ingen den siste.
        classes = {self.class_of(index) for index, new in zip(indexes, values) if new}
        self._last_class = classes.pop() if len(classes) == 1 else self._last_class
        codes = self.session.specification.codes
        first, *others = together
        common = [(name, value) for name, value in first if all((name, value) in other for other in others)]
        names = ", ".join(coded(value, codes.get(name, {}).get(value)) for name, value in common)
        serials = [serial for step in steps for serial in step["objekt"]]
        points = not any(index in self.workspace.layers.areas for index in indexes)
        one, many = ("Punkt", "punkt") if points else ("Flate", "flater")
        which = f"{one} {serials[0]} er endret" if len(serials) == 1 else f"{len(serials)} {many} er endret"
        new = [str(problem) for problem in (*result.new.rules, *result.new.findings)]
        if len(new) > 3:
            new = [*new[:2], f"{len(new) - 2} merknader til"]
        self.workspace.message.emit(". ".join([f"{which}: {names}" if names else which, *new]))

    # Kopiering

    def _copy_targets(self) -> list[int]:
        """Serienumrene til det som er valgt. Er ingenting valgt, velges det under pekeren."""
        if not self._in_menu and self.workspace.pointer:
            index, curve = self._at(self.workspace.pointer)
            if curve is not None:
                self.workspace.choose_curve(curve)
            elif index is not None:
                self.workspace.select(index)
            self.show_surface()
        if not self._in_menu:
            self.workspace.message.emit("Velg først det som skal få egenskapene: flater, punkt eller en grense")
        return [group.serial for group in self._in_menu]

    def _named(self, serials: list[int]) -> str:
        if len(serials) == 1:
            return group_name(self.session.document.by_serial[serials[0]])
        return f"{len(serials)} grupper"

    def _copy_changed(self, action: QAction) -> None:
        if not action.isChecked():
            self.stop_tool()
            return
        if self.drawing or not (targets := self._copy_targets()):
            action.setChecked(False)
            return
        self.surface.commit()
        self._release(action)
        self._choose_class(None)
        self.copy_tool.begin(self._named(targets), targets, self.workspace.pointer)

    def _copy_from(self, source: int) -> None:
        """Brukeren har klikket på gruppen det skal kopieres fra."""
        targets = [group.serial for group in self._in_menu if group.serial != source]
        if not targets:
            self.workspace.message.emit("Klikk på en annen gruppe enn den som er valgt")
            return
        chosen = None
        if self.copy_some.isChecked():
            document = self.session.document
            rows = copyable(document, source, targets, self.session.specification)
            name = group_name(document.by_serial[source])
            dialog = CopyDialog(name, self._named(targets), rows, self._copy_choices, self.parent())
            accepted = dialog.exec()
            choices = dialog.choices
            dialog.deleteLater()
            if not accepted:
                return  # Verktøyet er fortsatt på, så brukeren kan klikke på en annen.
            self._copy_choices |= choices
            chosen = {path for path, on in choices.items() if on}
        self.stop_tool()
        self._copy(source, targets, chosen)

    def _copy_again(self) -> None:
        if not self.session or self._busy():
            return
        if not self._copied:
            self.workspace.message.emit("Ingenting er kopiert ennå. Bruk «Kopier alle egenskaper fra …» først")
            return
        if targets := self._copy_targets():
            self.surface.commit()
            self._copy(self._copied[0], targets, self._copied[1])

    def _copy(self, source: int, targets: list[int], chosen: set[str] | None) -> None:
        """Kopier egenskapene i ``chosen``, eller alle, når målet kan ha dem."""
        before = self.session.document
        try:
            rows = copyable(before, source, targets, self.session.specification)
            paths = [row.path for row in rows if not row.obstacle and (chosen is None or row.path in chosen)]
            name = group_name(before.by_serial[source])
            if not paths:
                self.workspace.message.emit(f"Ingenting å kopiere fra {name} til {self._named(targets)}")
                return
            result = self.session.run("kopier", {"fra": source, "til": targets, "egenskap": paths})
        except FAILURES as error:
            self.workspace.message.emit(f"Ikke kopiert. {reason(error)}")
            return
        self._copied = source, chosen
        names = f"{_and(paths) if len(paths) <= 4 else f'{len(paths)} egenskaper'} fra {name}"
        if self.session.document is before:
            self.workspace.message.emit(f"{self._named(targets)} har alt samme {names}")
            return
        self.workspace.edited.emit(before)
        findings = map(str, (*result.new.rules, *result.new.findings))
        self.workspace.message.emit(". ".join([f"Kopierte {names} til {self._named(targets)}", *findings]))

    @property
    def _free_text(self) -> FreeText | None:
        specification = self.session.specification if self.session else None
        return specification.free_text if specification else None

    def _title_of(self, name: str) -> str:
        return self.session.specification.titles.get(name, name.capitalize())

    def _text_of(self, group: Group) -> str:
        try:
            return free_text(group, self._free_text.property)
        except SosiError:
            return ""  # Står flere ganger. Da sier verktøyet fra når den skal endres.

    def _show_texts(self) -> None:
        """Vis friteksten til det som er valgt."""
        groups = self._in_menu
        definition = self._free_text if groups else None
        self.surface.optional.show_text(self._title_of(definition.property) if definition else "")
        if definition:
            initials = self.registration.initials.text()
            hint = f"{initials} fritekst" if initials else "Fritekst"
            self.surface.text.show_texts(tuple(group.serial for group in groups), [self._text_of(group) for group in groups], hint)

    def _write_text(self) -> None:
        """Gå til feltet for fritekst. Er ingenting valgt, gjelder det den under pekeren."""
        if not self.session or self._busy():
            return
        if not self._free_text:
            self.workspace.message.emit("Spesifikasjonen for filen har ingen fritekst")
            return
        if not self._in_menu:
            index = self._object_at(self.workspace.pointer, others=True) if self.workspace.pointer else None
            if index is None:
                self.workspace.message.emit("Velg en flate, grense eller et punkt først, eller pek på flaten og bruk hurtigtasten")
                return
            self.workspace.select(index)
            self.show_surface()
        self.surface.text.setFocus()
        self.surface.text.end(False)

    def _change_text(self, text: str) -> None:
        """Skriv friteksten på det som er valgt, med initialene foran."""
        field = self.surface.text
        text = with_initials(text, self.registration.initials.text(), field.old)
        groups = self._in_menu
        serials = [group.serial for group in groups]
        before = self.session.document
        try:
            self.session.run("streng", {"objekt": serials, "tekst": text})
        except FAILURES as error:
            self._show_texts()
            self.workspace.message.emit(f"Ikke endret. {error}")
            return
        if self.session.document is before:
            self._show_texts()
            return
        self.workspace.edited.emit(before)
        name = self._title_of(self._free_text.property)
        which = _which(groups)
        which = which[0].lower() + which[1:]
        self.workspace.message.emit(f"{name} på {which}: {text}" if text else f"{name} på {which} er fjernet")

    # Klassene

    def use_quick_class(self, number: int, _checked: bool = False, pointing: bool = True) -> None:
        if values := self.quick.classes.get(number):
            self._set_class(values, pointing)
        elif self.session:
            self.workspace.message.emit(f"Hurtigklasse {number} er tom")

    def _repeat(self) -> None:
        if self._last_class:
            self._set_class(self._last_class)
        elif self.session:
            self.workspace.message.emit("Ingen klasse å gjenta ennå. Endre en flate, eller hent klassen fra en")

    def _fetch(self) -> None:
        """Hent klassen fra flaten under pekeren. Er andre flater valgt, får de den med en gang."""
        if not self.session or self._busy():
            return
        index = self._object_at(self.workspace.pointer) if self.workspace.pointer else None
        values = self.class_of(index) if index is not None else None
        if not values:
            self.workspace.message.emit("Pek på en flate i kartet for å hente klassen")
            return
        self._last_class = values
        if self._choosing_class or any(other != index for other in self.workspace.chosen):
            self._set_class(values)
        else:
            self.workspace.message.emit(f"Hentet {self.quick.name(values)}")

    def _set_class(self, values: Class, pointing: bool = True) -> None:
        """Gi de valgte flatene hele klassen. Er ingen valgt, gjelder det flaten under pekeren."""
        rule = self.quick.rule
        if self._busy():
            return
        if not rule or values not in rule.allowed:
            self.workspace.message.emit("Klassen kan ikke brukes i denne filen")
            return
        if self._choosing_class:
            # Et punkt må ha en klasse, så der slår ikke samme tast den av.
            off = values == self.new_class and not self.new_point.isChecked()
            self._choose_class(None if off else values)
            return
        indexes = self.workspace.chosen
        if not indexes and pointing and self.workspace.pointer:
            found = self._object_at(self.workspace.pointer)
            indexes = [] if found is None else [found]
        if not indexes:
            self.workspace.message.emit("Velg en flate først, eller pek på den og bruk hurtigtasten")
            return
        found = [self._editable(index) for index in indexes]
        if any(other is not rule for other, _ in found):
            self.workspace.message.emit("Egenskapene til flaten kan ikke endres her")
            return
        self._last_class = values
        new = [{n: v for n, v, o in zip(rule.properties, values, before) if v != o} for _, before in found]
        if any(new):
            self.change_properties(new, indexes)
        else:
            self.workspace.message.emit(f"Er alt {self.quick.name(values)}")

    @property
    def _surface_tool(self) -> SurfaceTool | None:
        """Verktøyet som lager nye flater, når det er i bruk."""
        tool = self.canvas.mapTool()
        return tool if isinstance(tool, SurfaceTool) else None

    @property
    def _choosing_class(self) -> bool:
        """Om en klasse gjelder de neste nye flatene, og ikke den som nettopp ble tegnet."""
        tool = self._surface_tool
        just_drawn = self._drawn is not None and self._drawn == self.workspace.selected
        return tool is not None and (tool.drawing or self.new_class is not None or not just_drawn)

    def _choose_class(self, values: Class | None) -> None:
        """Gi de neste nye flatene denne klassen, til brukeren velger en annen eller avslutter verktøyet."""
        if values == self.new_class:
            return
        self.new_class = values
        name = self.quick.name(values) if values else ""
        self._show_class()
        self.quick.mark(values)
        for tool in (self.split_tool, self.island_tool, self.point_tool):
            if tool:
                tool.new_class = dict(zip(self.quick.rule.properties, values)) if values else None
                tool.refresh()
        self._last_class = values or self._last_class
        if not any(tool and tool.drawing for tool in (self.split_tool, self.island_tool)):
            self.workspace.message.emit(
                f"Nye punkt blir {name}. Klikk i området punktet gjelder"
                if values and self.new_point.isChecked()
                else f"Nye flater blir {name}. Samme tast en gang til slår det av"
                if values
                else "Velg klassen til punktet, med Alt+1 til Alt+9, C eller V"
                if self.new_point.isChecked()
                else "Nye flater får samme klasse som flaten de kommer fra"
            )

    def _show_class(self) -> None:
        which = "Nye punkt" if self.new_point.isChecked() else "Nye flater"
        self.class_label.setText(f"{which} blir: {self.quick.name(self.new_class)}" if self.new_class else "")

    def _busy(self) -> bool:
        """Om et verktøy er i bruk, så flatene ikke bør endres nå."""
        tool = self.canvas.mapTool()
        ready = tool is self.move_tool and not (self.move_tool and self.move_tool.dragging)
        ready |= tool is self.redraw_tool and not (tool and tool.drawing)
        # Flaten som nettopp ble dannet, skal kunne få en klasse med en gang.
        ready |= tool is not None and tool is self.form_tool
        ready |= self._surface_tool is not None
        if not ready:
            self.workspace.message.emit("Avslutt verktøyet med Esc før du endrer flaten")
        return not ready

    def class_of(self, index: int) -> Class | None:
        rule, values = self._editable(index)
        return tuple(values) if rule and rule is self.quick.rule and None not in values else None

    def _edit_quick_classes(self) -> None:
        if self.quick.rule is None:
            self.workspace.message.emit("Hurtigklassene kan bare endres når en AR5-fil er åpen")
            return
        self.quick.edit(self.class_of(self.workspace.selected) if self.workspace.selected is not None else None, self.parent()).exec()

    def show_class_keys(self) -> None:
        form = QKeySequence.SequenceFormat.NativeText
        self.quick.show_keys({number: a.shortcut().toString(form) for number, a in self.class_actions.items()})

    # Registreringen

    def _registration_changed(self) -> None:
        summary = self.registration.summary
        self.registration_fold.set_summary(summary or "av", bool(summary))
        if self.session:
            self.session.photo_date = self.registration.date
            self.session.registration = self.registration.values
            if self.point_tool:
                self.point_tool.refresh()
            if self.workspace.chosen:
                self._show_texts()

    def use_photo_date(self, chosen: date) -> None:
        if self.registration.use_date(chosen):
            self.workspace.message.emit(f"Fotodatoen {chosen:%d.%m.%Y} settes på det du endrer")
        else:
            self.workspace.message.emit("Spesifikasjonen for filen har ingen regler for fotodato")


def _toggled(values: list[int], value: int) -> list[int]:
    """Listen med verdien lagt til, eller tatt bort når den alt er der."""
    return [other for other in values if other != value] if value in values else [*values, value]


def _detail(group: Group, name: str) -> str:
    try:
        return detail(group, name)
    except SosiError:
        return ""  # Står flere ganger. Da sier verktøyet fra når den skal endres.


def _which(groups: list[Group]) -> str:
    """Objektene slik de omtales i en melding."""
    kind = "Grense" if groups[0].name in CURVES else "Flate" if groups[0].name == "FLATE" else "Punkt"
    if len(groups) == 1:
        return f"{kind} {groups[0].serial}"
    return f"{len(groups)} {'grenser' if kind == 'Grense' else 'flater' if kind == 'Flate' else 'punkt'}"


def _and(texts: Iterable[str]) -> str:
    *first, last = texts
    return f"{', '.join(first)} og {last}" if first else last
