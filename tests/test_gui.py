"""Kartvinduet, styrt med mus og tastatur. Hoppes over uten QGIS."""

import gc
import json
import os
import subprocess
import sys
import time
import urllib.request
import weakref
from datetime import date
from math import pi, sin
from pathlib import Path

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE, delete_now  # noqa: E402
from map_server import NIB_COLOR, PASSWORD, USER, WMS_COLOR, WMTS_COLOR  # noqa: E402
from qgis.core import Qgis, QgsApplication, QgsPointXY, QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import QDate, QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent, QWheelEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton, QTabBar, QTreeWidget  # noqa: E402

from ardig.gui.files import backup, progress  # noqa: E402
from ardig.gui.view import style  # noqa: E402
from ardig.gui.visualisation import background, nib  # noqa: E402
from ardig.gui.settings.shortcuts import SETTING, KeyEdit, ShortcutDialog  # noqa: E402
from ardig.gui.window import Window  # noqa: E402
from ardig.sosi import Document, SosiError  # noqa: E402

LEFT = Qt.MouseButton.LeftButton
SMALL = "0,40 daa er under minstearealet på 2 daa"


def pixel(window, n, e) -> QPoint:
    point = window.canvas.getCoordinateTransform().transform(QgsPointXY(e, n))
    return QPoint(round(point.x()), round(point.y()))


def move_mouse(window, place, button=Qt.MouseButton.NoButton) -> None:
    # QTest.mouseMove sier ikke fra om at en knapp er nede.
    view, at = window.canvas.viewport(), QPointF(pixel(window, *place))
    none, keys = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(QEvent.Type.MouseMove, at, QPointF(view.mapToGlobal(at.toPoint())), none, button, keys)
    QgsApplication.sendEvent(view, event)


def drag(window, start, *stops, release=True):
    view = window.canvas.viewport()
    move_mouse(window, start)
    QTest.mousePress(view, LEFT, pos=pixel(window, *start))
    for stop in stops:
        move_mouse(window, stop, LEFT)
        QgsApplication.processEvents()
    if release:
        QTest.mouseRelease(view, LEFT, pos=pixel(window, *stops[-1]))
        QgsApplication.processEvents()


def move_point(window, start, *stops, release=True):
    """Velg grensen eller punktet med et klikk, og dra i det etterpå."""
    click(window, *start)
    drag(window, start, *stops, release=release)


def areas(window) -> dict[int, float]:
    features = window.workspace.layers.surfaces.getFeatures()
    return {f["serie"]: f.geometry().area() for f in features}


def message(window) -> str:
    return window.statusBar().currentMessage()


def test_map_tries_fewer_places_for_area_labels_when_zoomed_out(window):
    for scale, expected in ((2000, 2.5), (5000, 0.2), (2000, 2.5)):
        window.canvas.zoomScale(scale)
        engine = window.canvas.mapSettings().labelingEngineSettings()
        assert engine.maximumPolygonCandidatesPerCmSquared() == expected


def test_half_fetched_maps_are_not_shown(window):
    """QGIS 3.44 kan krasje når WMS-leseren tegner flisene den har, mens resten hentes."""
    assert not window.canvas.mapSettings().testFlag(Qgis.MapSettingsFlag.RenderPartialOutput)


def test_shows_every_surface_and_curve(window):
    assert window.workspace.layers.curves.featureCount() == 4
    assert areas(window) == pytest.approx({5: 10025, 6: 9575, 7: 400})
    assert window.workspace.layers.hidden == 0
    assert message(window).startswith("3 flater, 0 feil")
    assert window.workspace.layers.surfaces.crs().authid() == "EPSG:25833"


def test_drag_moves_the_boundary_for_both_surfaces(window):
    before = areas(window)
    move_point(window, (6600060, 100099), (6600060, 100095), (6600060, 100080))
    after = areas(window)
    assert after[5] - before[5] == pytest.approx(-19 * 35, abs=15)
    assert after[5] + after[6] == pytest.approx(before[5] + before[6])
    assert after[7] == before[7]
    assert "Berørte flater: 5, 6" in message(window)
    assert window.isWindowModified()

    window.editing.undo()
    assert areas(window) == before
    assert window.workspace.session.document.to_bytes() == FILE.read_bytes()
    assert not window.isWindowModified()
    window.editing.redo()
    assert areas(window) == after


def test_lines_follow_the_pointer_on_every_curve(window):
    move_point(window, (6600100, 100100), (6600100, 100120), release=False)
    band = window.editing.move_tool._band
    assert band.isVisible() and not band.boundingRect().isEmpty()
    assert band.size() == 3  # én strek for hver kurve som møtes i knutepunktet
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert band.size() == 0


def test_node_moves_on_all_curves(window):
    move_point(window, (6600100, 100100), (6600100, 100120))
    ends = {window.workspace.session.document.by_serial[s].coordinates[i] for s, i in ((1, -1), (2, 0), (3, -1))}
    assert len(ends) == 1 and ends != {(10000, 10000)}


def view_center(window) -> tuple[float, float]:
    center = window.canvas.extent().center()
    return center.y(), center.x()


def test_dragging_a_boundary_that_is_not_chosen_moves_the_map(window):
    n, e = view_center(window)
    drag(window, (6600060, 100099), (6600060, 100105), (6600060, 100129))
    assert view_center(window) == (pytest.approx(n, abs=1), pytest.approx(e - 30, abs=1))
    assert not window.workspace.session.can_undo and window.workspace.curve is None

    # En valgt flate gjør ikke grensene rundt den mulige å dra i.
    click(window, 6600050, 100060)
    assert len(window.workspace.chosen) == 1
    drag(window, (6600060, 100099), (6600060, 100105), (6600060, 100129))
    assert not window.workspace.session.can_undo


def test_only_the_chosen_boundary_can_be_dragged_until_escape(window):
    click(window, 6600060, 100099)
    assert window.workspace.curve == 1 and message(window).startswith("Grense 1 er valgt")
    n, e = view_center(window)
    drag(window, (6600060, 100160), (6600060, 100150), (6600060, 100130))  # øya er en annen grense
    assert view_center(window) == (pytest.approx(n, abs=1), pytest.approx(e + 30, abs=1))
    assert not window.workspace.session.can_undo and window.workspace.curve == 1
    drag(window, (6600060, 100099), (6600060, 100090))
    drag(window, (6600060, 100090), (6600060, 100080))
    assert len(window.workspace.session._undo) == 2 and window.workspace.curve == 1
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert window.workspace.curve is None
    drag(window, (6600060, 100080), (6600060, 100070))
    assert len(window.workspace.session._undo) == 2


def test_a_slightly_unsteady_click_is_still_a_click(window):
    view, start = window.canvas.viewport(), pixel(window, 6600060, 100099)
    before = view_center(window)
    for _ in range(2):  # det andre klikket er på et punkt som kan dras
        QTest.mousePress(view, LEFT, pos=start)
        at = QPointF(start + QPoint(2, 1))
        none, keys = Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier
        moved = QMouseEvent(QEvent.Type.MouseMove, at, QPointF(view.mapToGlobal(at.toPoint())), none, LEFT, keys)
        QgsApplication.sendEvent(view, moved)
        QTest.mouseRelease(view, LEFT, pos=start + QPoint(2, 1))
        assert window.workspace.curve == 1
    assert view_center(window) == before and not window.workspace.session.can_undo


def test_click_and_drag_in_quick_succession_moves_the_point(window):
    click(window, 6600060, 100099)
    view = window.canvas.viewport()
    # Qt sender et dobbeltklikk i stedet for det andre trykket.
    at = QPointF(pixel(window, 6600060, 100099))
    event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick, at, QPointF(view.mapToGlobal(at.toPoint())), LEFT, LEFT, Qt.KeyboardModifier.NoModifier
    )
    QgsApplication.sendEvent(view, event)
    move_mouse(window, (6600060, 100080), LEFT)
    QTest.mouseRelease(view, LEFT, pos=pixel(window, 6600060, 100080))
    assert window.workspace.session.can_undo


def test_pointer_shows_what_can_be_chosen_and_dragged(window):
    cursors = Qt.CursorShape
    move_mouse(window, (6600050, 100030))
    assert window.canvas.cursor().shape() == cursors.OpenHandCursor
    move_mouse(window, (6600060, 100099))
    assert window.canvas.cursor().shape() == cursors.PointingHandCursor and not window.editing.move_tool._marker.isVisible()
    click(window, 6600060, 100099)
    assert window.canvas.cursor().shape() == cursors.CrossCursor and window.editing.move_tool._marker.isVisible()


def test_illegal_place_is_shown_and_refused(window):
    move_point(window, (6600060, 100099), (6600060, 100150), release=False)
    assert message(window).startswith("Ikke lov her. .FLATE")
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100150))
    assert message(window).startswith("Ikke flyttet. .FLATE")
    assert window.workspace.session.document.to_bytes() == FILE.read_bytes()
    assert not window.workspace.session.can_undo


def test_escape_and_plain_click_change_nothing(window):
    move_point(window, (6600060, 100099), (6600060, 100090), release=False)
    assert "Berørte flater: 5, 6" in message(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert message(window) == "Flyttingen er avbrutt"
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100090))
    assert not window.workspace.session.can_undo
    QTest.mouseClick(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060.5, 100099.5))
    assert not window.workspace.session.can_undo


def test_dragging_beside_a_point_moves_the_map(window):
    before = window.canvas.extent().center()
    drag(window, (6600050, 100030), (6600050, 100040), (6600050, 100060))
    after = window.canvas.extent().center()
    assert after.x() - before.x() == pytest.approx(-30, abs=1)
    assert not window.workspace.session.can_undo


def test_points_can_be_grabbed_after_a_move_and_an_undo(window):
    move_point(window, (6600060, 100099), (6600060, 100080))
    move_point(window, (6600060, 100080), (6600060, 100070))
    assert len(window.workspace.session._undo) == 2
    window.editing.undo()
    window.editing.undo()
    move_point(window, (6600060, 100099), (6600060, 100090))
    assert window.workspace.session.can_undo


def test_save_and_reopen(window, tmp_path, monkeypatch):
    move_point(window, (6600060, 100099), (6600060, 100080))
    out = tmp_path / "ut.sos"
    assert window.files.save_to(out)
    assert not window.isWindowModified()
    assert Document.read(out).text == window.workspace.session.document.text
    after = areas(window)
    assert window.open(out)
    assert areas(window) == pytest.approx(after)
    assert window.workspace.layers.surfaces.featureCount() == 3

    shown = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[-1]))
    assert not window.files.save_to(out)
    assert not window.open(tmp_path / "finnes_ikke.sos")
    assert len(shown) == 2
    assert window.workspace.session.path == out


@pytest.mark.parametrize("answer, closes", [("Discard", True), ("Cancel", False)])
def test_closing_asks_about_unsaved_changes(window, monkeypatch, answer, closes):
    move_point(window, (6600060, 100099), (6600060, 100080))
    choice = getattr(QMessageBox.StandardButton, answer)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: choice)
    assert window.close() is closes


def labels(window) -> dict[int, str]:
    return {f["serie"]: f["areal"].replace("\N{NO-BREAK SPACE}", " ") for f in window.workspace.layers.surfaces.getFeatures()}


def test_areas_in_daa_follow_the_geometry(window):
    assert labels(window) == {5: "10,0 daa", 6: "9,6 daa", 7: "0,40 daa"}
    move_point(window, (6600060, 100099), (6600060, 100080), release=False)
    assert message(window).startswith("Flate 5: fra 10,03 daa til 9,")
    assert "Flate 6: fra 9,58 daa til 10," in message(window)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100080))
    after = areas(window)
    assert labels(window)[5] == f"{after[5] / 1000:.1f} daa".replace(".", ",")
    assert {s: float(window.workspace.layers.areas[i]) for i, s in ((5, 5), (6, 6), (7, 7))} == pytest.approx(after)
    window.editing.undo()
    assert labels(window)[5] == "10,0 daa"


def shown(window) -> list[str]:
    """Teksten i panelet for flaten under pekeren, ovenfra og ned."""
    texts = [w for w in window.editing.surface.findChildren(QLabel) if w.isVisible() and w.text()]
    texts.sort(key=lambda w: (w.y() // 10, w.x()))
    return [w.text().replace("\N{NO-BREAK SPACE}", " ") for w in texts]


def test_panel_shows_the_surface_under_the_pointer(window):
    move_mouse(window, (6600050, 100030))
    assert shown(window)[:3] == ["21 (Fulldyrka jord)", "Flate 5", "10,03 daa"]
    move_mouse(window, (6600050, 100150))
    assert shown(window)[:3] == ["60 (Myr)", "Flate 7", "0,40 daa"]  # øya, ikke skogen rundt
    assert shown(window)[-1].endswith(SMALL)
    move_mouse(window, (6600050, 100300))
    assert shown(window) == [
        "Pek på en flate i kartet for å se areal og egenskaper. Klikk på den for å endre, "
        "og hold Ctrl for å velge flere. Shift og dra velger med boks."
    ]


def test_panel_compares_areas_while_dragging(window):
    move_point(window, (6600060, 100099), (6600060, 100080), release=False)
    text = shown(window)
    assert text[0] == "Areal etter endring"
    assert {"21 (Fulldyrka jord)", "30 (Skog)"} <= set(text)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600060, 100080))
    assert "Areal etter endring" not in shown(window)


def test_panel_follows_a_rejected_and_a_cancelled_move(window):
    move_point(window, (6600060, 100099), (6600060, 100090), (6600060, 100150), release=False)
    assert shown(window)[0] == "Ikke lov her"
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert shown(window)[0] == "Grense"


def test_theme_is_remembered(window):
    light = window.canvas.canvasColor()
    window.settings.theme_action.trigger()
    dark = window.canvas.canvasColor()
    assert dark != light
    again = Window()
    assert again.canvas.canvasColor() == dark
    again.dispose()


@pytest.fixture
def only_areas(tmp_path):
    """Testfilen uten brudd på regelen om lovlige kombinasjoner."""
    data = FILE.read_bytes()
    for code, rest in ((b"21", b"98 98 44"), (b"30", b"31 13 44"), (b"60", b"39 11 45")):
        a, b, c = rest.split()
        new = b"..ARTYPE %s\n..ARTRESLAG %s\n..ARSKOGBON %s\n..ARGRUNNF %s\n" % (code, a, b, c)
        data = data.replace(b"..ARTYPE %s\n" % code, new)
    path = tmp_path / "flater.sos"
    path.write_bytes(data)
    return path


def test_ar50_is_not_checked_against_ar5(window, only_areas):
    data = only_areas.read_bytes()
    catalog = b"..SOSI-VERSJON 4.5\n..OBJEKTKATALOG\n...KORTNAVN AR50\n...VERSJON 20220523\n"
    only_areas.write_bytes(data.replace(b"..SOSI-VERSJON 4.5\n", catalog).replace(b"..ARTYPE 21\n", b"..ARTYPE 20\n"))
    assert window.open(only_areas)
    assert window.workspace.session.specification is None
    assert "Merknader" not in message(window)
    click(window, 6600060, 100099)
    assert window.workspace.curve is not None


def test_small_surfaces_are_marked_while_editing(window, only_areas):
    assert window.open(only_areas)
    assert "Merknader fra FKB-AR5: 1" in message(window)

    def marked():
        return [f["serie"] for f in window.workspace.layers.marked.getFeatures()]

    assert marked() == [7]
    # Øya blir større enn 2 daa når ett hjørne dras ut, og liten igjen etterpå.
    move_point(window, (6600060, 100160), (6600095, 100195), release=False)
    assert "Flate 7: fra 0,40 daa til 1," in message(window)
    assert "er under minstearealet på 2 daa" in message(window)
    QTest.mouseRelease(window.canvas.viewport(), LEFT, pos=pixel(window, 6600095, 100195))
    move_point(window, (6600060, 100140), (6600095, 100105))
    assert "minstearealet" not in message(window)
    assert marked() == []
    window.editing.undo()
    assert marked() == [7]
    window.view.remarks.trigger()
    assert window.workspace.layers.marked not in window.canvas.layers()


def click(window, n, e, key=Qt.KeyboardModifier.NoModifier):
    move_mouse(window, (n, e))
    QTest.mouseClick(window.canvas.viewport(), LEFT, key, pixel(window, n, e))


def choices(window) -> list[str]:
    """Navnene listene viser, uten koden foran."""
    texts = [c.currentText() or c.placeholderText() for c in window.editing.surface.editor.choices.values()]
    return [text.partition(" (")[2].rstrip(")") or text for text in texts]


def test_lists_show_the_code_before_the_name(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    shown = [choice.currentText() for choice in window.editing.surface.editor.choices.values()]
    assert shown == ["21 (Fulldyrka jord)", "98 (Ikke relevant)", "98 (Ikke relevant)", "44 (Jorddekt)"]


def choose(window, name: str, text: str):
    choice = window.editing.surface.editor.choices[name]
    index = choice.findText(f" ({text})", Qt.MatchFlag.MatchEndsWith)
    assert index >= 0, [choice.itemText(i) for i in range(choice.count())]
    choice.setCurrentIndex(index)
    choice.activated.emit(index)


def test_clicked_surface_can_be_edited(window, only_areas):
    assert window.open(only_areas)
    move_mouse(window, (6600050, 100030))
    assert not window.editing.surface.editor.isVisible()
    click(window, 6600050, 100030)
    assert window.editing.surface.editor.isVisible() and window.workspace.outline.size() > 0
    assert choices(window) == ["Fulldyrka jord", "Ikke relevant", "Ikke relevant", "Jorddekt"]

    # Panelet holder på den valgte flaten når pekeren flyttes.
    move_mouse(window, (6600050, 100150))
    assert "Flate 5" in shown(window)

    # Grunnforholdet beholdes, og ingenting endres før alt er valgt.
    before = window.workspace.session.document
    choose(window, "ARTYPE", "Skog")
    assert choices(window) == ["Skog", "Mangler", "Mangler", "Mangler"]
    choose(window, "ARTRESLAG", "Barskog")
    assert window.workspace.session.document is before
    choose(window, "ARSKOGBON", "Høy")
    assert choices(window) == ["Skog", "Barskog", "Høy", "Jorddekt"]
    surface = window.workspace.session.document.by_serial[5]
    assert [surface.values(n)[0] for n in ("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF")] == ["30", "31", "14", "44"]
    assert message(window).startswith("Flate 5 er endret: 30 (Skog), 31 (Barskog), 14 (Høy)")
    assert {f["serie"]: f["artype"] for f in window.workspace.layers.surfaces.getFeatures()}[5] == "30"

    window.editing.undo()
    assert choices(window)[0] == "Fulldyrka jord"
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()


def test_several_surfaces_are_changed_in_one_step(window, only_areas):
    names = ("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF")
    ctrl = Qt.KeyboardModifier.ControlModifier

    def values(serial):
        return [window.workspace.session.document.by_serial[serial].values(name)[0] for name in names]

    assert window.open(only_areas)
    click(window, 6600050, 100030)
    click(window, 6600020, 100180, ctrl)
    assert window.workspace.selected is None
    assert "2 flater er valgt" in shown(window) and "19,60 daa" in shown(window)
    assert choices(window) == ["Flere verdier", "Flere verdier", "Flere verdier", "Jorddekt"]
    # Treslagene som kan velges må være lovlige på begge flatene, og fulldyrka jord har ingen.
    assert not window.editing.surface.editor.choices["ARTRESLAG"].isEnabled()

    # Skogen beholder treslaget sitt, men et valg gjelder begge.
    choose(window, "ARTYPE", "Skog")
    assert choices(window) == ["Skog", "Mangler på noen", "Mangler på noen", "Mangler på noen"]
    choose(window, "ARTRESLAG", "Lauvskog")
    choose(window, "ARSKOGBON", "Høy")
    assert values(5) == values(6) == ["30", "32", "14", "44"]
    assert message(window).startswith("2 flater er endret: 32 (Lauvskog), 14 (Høy)")
    assert choices(window) == ["Skog", "Lauvskog", "Høy", "Jorddekt"]

    window.editing.undo()
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    assert not window.workspace.session.can_undo and "2 flater er valgt" in shown(window)

    # Shift på en valgt flate tar den bort, og utenfor flatene skjer ingenting.
    click(window, 6600050, 100030, ctrl)
    assert window.workspace.selected is not None and "Flate 6" in shown(window)
    click(window, 6600050, 100300, ctrl)
    assert "Flate 6" in shown(window)


NAMES = ("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF")


def values(window, serial) -> str:
    return " ".join(window.workspace.session.document.by_serial[serial].values(name)[0] for name in NAMES)


def test_one_key_sets_the_whole_class(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    QTest.keyClick(canvas, key.Key_4, Qt.KeyboardModifier.AltModifier)
    assert values(window, 5) == "30 31 13 44"
    assert message(window).startswith("Flate 5 er endret: 30 (Skog), 31 (Barskog), 13 (Middels)")
    window.editing.undo()
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()

    # Uten en valgt flate gjelder tasten den under pekeren, men ikke etter at pekeren har forlatt kartet.
    QTest.keyClick(canvas, key.Key_Escape)
    move_mouse(window, (6600050, 100030))
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    assert values(window, 5) == "11 98 98 98" and window.workspace.selected is None
    QgsApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))
    QTest.keyClick(canvas, key.Key_1, Qt.KeyboardModifier.AltModifier)
    assert values(window, 5) == "11 98 98 98" and message(window).startswith("Velg en flate først")

    # V gjentar den forrige på begge de valgte flatene.
    click(window, 6600020, 100180)
    click(window, 6600050, 100150, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(canvas, key.Key_V)
    assert values(window, 6) == values(window, 7) == "11 98 98 98"


def test_class_is_fetched_from_the_surface_under_the_pointer(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    QTest.keyClick(canvas, key.Key_V)
    assert message(window).startswith("Ingen klasse å gjenta")
    click(window, 6600050, 100030)
    move_mouse(window, (6600020, 100180))
    QTest.keyClick(canvas, key.Key_C)
    assert values(window, 5) == values(window, 6) == "30 31 13 44"

    # Uten andre valgte flater blir klassen bare husket.
    QTest.keyClick(canvas, key.Key_Escape)
    move_mouse(window, (6600050, 100150))
    before = window.workspace.session.document
    QTest.keyClick(canvas, key.Key_C)
    assert window.workspace.session.document is before and message(window) == "Hentet 60, 39, 11, 45 (Myr, ikke tresatt, impediment, organiske jordlag)"
    move_mouse(window, (6600050, 100030))
    QTest.keyClick(canvas, key.Key_V)
    assert values(window, 5) == "60 39 11 45"


def test_class_is_not_set_in_the_middle_of_something_else(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.merge.trigger()
    QTest.keyClick(canvas, key.Key_4, Qt.KeyboardModifier.AltModifier)
    assert not window.workspace.session.can_undo and message(window).startswith("Avslutt verktøyet")
    # «Tegn om» kan stå på mens klassen endres, men ikke midt i en linje.
    window.editing.redraw.trigger()
    draw(window, (6600050, 100120))
    QTest.keyClick(canvas, key.Key_4, Qt.KeyboardModifier.AltModifier)
    assert not window.workspace.session.can_undo and window.editing.redraw_tool.drawing
    QTest.keyClick(canvas, key.Key_Escape)
    QTest.keyClick(canvas, key.Key_4, Qt.KeyboardModifier.AltModifier)
    assert values(window, 5) == "30 31 13 44" and window.editing.redraw.isChecked()


def test_quick_classes_can_be_changed_and_are_remembered(window, only_areas):
    assert window.open(only_areas)
    panel = window.editing.quick
    assert panel.list.item(3).text() == "Alt+4  30, 31, 13, 44 (Barskog)"
    assert panel.list.item(3).toolTip() == "30, 31, 13, 44 (Skog, barskog, middels, jorddekt)"
    click(window, 6600050, 100150)
    dialog = panel.edit(window.editing.class_of(window.workspace.selected), window)
    dialog.show()
    dialog.use_button.click()
    dialog.list.setCurrentRow(1)
    dialog.clear_button.click()
    assert not dialog.clear_button.isEnabled()
    dialog.list.setCurrentRow(3)
    choice = dialog.editor.choices["ARSKOGBON"]
    choice.setCurrentIndex(choice.findText("14 (Høy)"))
    choice.activated.emit(choice.currentIndex())
    dialog.accept()
    expected = {1: ("60", "39", "11", "45"), 4: ("30", "31", "14", "44")}
    assert expected.items() <= panel.classes.items() and 2 not in panel.classes
    assert panel.list.count() == 8
    assert panel.list.item(2).text().startswith("Alt+4  30, 31, 14, 44 (")

    again = Window()
    assert again.open(only_areas) and again.editing.quick.classes == panel.classes
    again.dispose()

    # Et klikk i listen gir de valgte flatene klassen.
    click(window, 6600050, 100030)
    panel.list.itemClicked.emit(panel.list.item(2))
    assert values(window, 5) == "30 31 14 44"

    dialog = panel.edit(None, window)
    dialog.reset_button.click()
    dialog.accept()
    assert panel.classes == panel.standard and len(panel.classes) == 9


def test_new_area_type_gets_its_own_color_and_updates_remarks(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100150)
    choose(window, "ARTYPE", "Ferskvann")
    assert choices(window)[1:] == ["Ikke relevant"] * 3
    assert "81" in window.workspace.layers.area_types
    assert "81 (Ferskvann)" in [window.view.legend.item(i).text() for i in range(window.view.legend.count())]
    assert window.workspace.layers.marked.featureCount() == 1  # 0,4 daa er for lite uten opphav fra vanndata
    click(window, 6600050, 100150)
    window.workspace.outline.hide()
    window.view.labels.setChecked(False)
    window.view.labels_changed()
    assert color_at(window, 6600043, 100143) == (145, 231, 255)


def test_escape_and_click_outside_end_editing(window, only_areas):
    assert window.open(only_areas)
    for leave in (lambda: QTest.keyClick(window.canvas, Qt.Key.Key_Escape), lambda: click(window, 6600130, 100100)):
        click(window, 6600050, 100030)
        choose(window, "ARTYPE", "Skog")
        leave()
        assert window.workspace.selected is None and not window.editing.surface.editor.isVisible()
        assert not window.workspace.session.can_undo


def test_wheel_does_not_change_properties(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    choice = window.editing.surface.editor.choices["ARTYPE"]
    at = QPointF(5, 5)
    event = QWheelEvent(
        at, QPointF(choice.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, -120),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QgsApplication.sendEvent(choice, event)
    assert choice.currentText() == "21 (Fulldyrka jord)" and not window.workspace.session.can_undo


def test_boundary_of_the_selected_surface_can_be_moved(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    before = window.workspace.outline.asGeometry().area()
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert window.workspace.curve == 1 and window.workspace.chosen == []  # et klikk på grensen velger den i stedet for flaten
    click(window, 6600050, 100030)
    assert window.workspace.outline.asGeometry().area() < before
    window.editing.undo()
    assert window.workspace.outline.asGeometry().area() == pytest.approx(before)
    assert window.editing.surface.editor.isVisible()


def draw(window, *places):
    """Klikk ut en linje. Høyreklikk må gjøres etterpå."""
    for place in places:
        move_mouse(window, place)
        QTest.mouseClick(window.canvas.viewport(), LEFT, pos=pixel(window, *place))


def right_click(window, *place):
    """Avslutt linjen. Uten et sted er det klikket et sted som ikke gjør linjen hel."""
    QTest.mouseClick(
        window.canvas.viewport(), Qt.MouseButton.RightButton, pos=pixel(window, *place) if place else QPoint(20, 20)
    )
    QgsApplication.processEvents()


def test_surface_is_split_along_a_drawn_line(window, only_areas):
    assert window.open(only_areas)
    before = areas(window)
    window.editing.split.trigger()
    # Like ved grensen, så endene må festes til den.
    draw(window, (6600029.5, 100000.5))
    move_mouse(window, (6600029.5, 100101))
    assert window.editing.split_tool.valid
    assert {"Areal etter deling", "Del 1", "Del 2"} <= set(shown(window))
    assert message(window).startswith("Delene blir 7,") and window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    draw(window, (6600029.5, 100101))
    right_click(window)

    assert message(window).startswith("Flate 5 er delt i 7,")
    after = areas(window)
    assert set(after) - set(before) == {12}
    assert after[5] + after[12] == pytest.approx(before[5], abs=0.1)
    assert after[5] > after[12] and after[7] == before[7]
    # Den minste delen er valgt, så den kan få ny arealtype med en gang.
    assert window.editing.split.isChecked() and "Flate 12" in shown(window)
    choose(window, "ARTYPE", "Bebygd")
    assert window.workspace.session.document.by_serial[12].values("ARTYPE") == ["11"]
    assert window.workspace.session.document.by_serial[5].values("ARTYPE") == ["21"]
    line = window.workspace.session.document.by_serial[11]
    assert line.values("ARAVGRTYPE") == ["4206"]

    # Den nye grensen kan flyttes som andre grenser.
    window.editing.stop_tool()
    move_point(window, (6600100, 100100), (6600100, 100120))
    assert "Berørte flater" in message(window)
    for _ in range(3):
        window.editing.undo()
    assert areas(window) == before
    assert window.workspace.layers.curves.featureCount() == 4
    assert window.workspace.selected is None
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    for _ in range(3):
        window.editing.redo()
    assert set(areas(window)) == {5, 6, 7, 12}
    assert window.workspace.layers.surface_at(QgsPointXY(100050, 6600010)) is not None


def test_neighbour_is_merged_into_the_selected_surface(window, only_areas):
    assert window.open(only_areas)
    before = areas(window)
    click(window, 6600050, 100030)
    window.editing.merge.trigger()
    # Flate 7 er ikke nabo til flate 5.
    move_mouse(window, (6600050, 100150))
    assert not window.editing.merge_tool.valid and "Flate 5" in shown(window)
    click(window, 6600050, 100150)
    assert "felles grense" in message(window) and not window.workspace.session.can_undo
    move_mouse(window, (6600020, 100180))
    assert {"Areal etter sammenslåing", "Beholder", "21 (Fulldyrka jord)"} <= set(shown(window))
    assert message(window).startswith("Flaten blir 19,60 daa")
    click(window, 6600020, 100180)

    assert message(window).startswith("Flate 6 er slått sammen med 5, som nå er 19,60 daa")
    after = areas(window)
    assert after == pytest.approx({5: before[5] + before[6], 7: before[7]})
    assert window.workspace.layers.curves.featureCount() == 3
    assert not window.editing.merge.isChecked() and window.canvas.mapTool() is window.editing.move_tool
    assert "Flate 5" in shown(window)
    # Punktene på den fjernede grensen kan ikke tas tak i lenger.
    assert window.workspace.finder.nearest(6600060, 100099, 1) is None
    # Øya har fått en ny flate rundt seg, og kan slås sammen den også.
    # Pekeren er over den valgte flaten, så den er fortsatt den som utvides.
    window.editing.merge.trigger()
    click(window, 6600050, 100150)
    assert areas(window) == pytest.approx({5: 20000})
    assert window.workspace.layers.marked.featureCount() == 0

    window.editing.undo()
    window.editing.undo()
    assert areas(window) == before
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    window.editing.redo()
    assert set(areas(window)) == {5, 7}
    window.editing.undo()
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert "Berørte flater: 5, 6" in message(window)


def test_selected_surface_can_vanish_on_redo(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.merge.trigger()
    click(window, 6600020, 100180)
    window.editing.undo()
    click(window, 6600020, 100180)
    assert "Flate 6" in shown(window)
    window.editing.redo()
    assert window.workspace.selected is None


def test_selected_surfaces_are_merged_at_once(window, only_areas):
    assert window.open(only_areas)
    before = areas(window)
    click(window, 6600050, 100030)
    click(window, 6600020, 100180, Qt.KeyboardModifier.ControlModifier)
    window.editing.merge.trigger()
    assert areas(window) == pytest.approx({5: before[5] + before[6], 7: before[7]})
    assert not window.editing.merge.isChecked() and "Flate 5" in shown(window)
    assert message(window).startswith("2 flater er slått sammen til flate 5, som nå er 19,60 daa")
    window.editing.undo()
    assert areas(window) == pytest.approx(before) and not window.workspace.session.can_undo

    # 5 og 7 er ikke naboer, og da skjer ingenting.
    click(window, 6600050, 100030)
    click(window, 6600050, 100150, Qt.KeyboardModifier.ControlModifier)
    window.editing.merge.trigger()
    assert message(window).startswith("Ikke slått sammen") and not window.workspace.session.can_undo


def test_split_and_merge_replace_each_other(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.split.trigger()
    draw(window, (6600030, 99990))
    window.editing.merge.trigger()
    assert not window.editing.split.isChecked() and window.editing.merge.isChecked()
    assert window.canvas.mapTool() is window.editing.merge_tool and not window.editing.split_tool.drawing
    window.editing.split.trigger()
    assert window.editing.split.isChecked() and not window.editing.merge.isChecked()
    assert window.canvas.mapTool() is window.editing.split_tool
    window.editing.merge.trigger()
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert window.canvas.mapTool() is window.editing.move_tool and window.workspace.selected is not None


def test_marks_follow_split_surfaces(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100010)
    window.editing.split.trigger()
    draw(window, (6600002, 99990), (6600002, 100110))
    assert "er under minstearealet på 0,5 daa" in " ".join(shown(window))
    QTest.keyClick(window.canvas, Qt.Key.Key_Return)
    marked = {f["serie"] for f in window.workspace.layers.marked.getFeatures()}
    assert marked == {7, 12}
    window.editing.undo()
    assert {f["serie"] for f in window.workspace.layers.marked.getFeatures()} == {7}


def test_line_that_does_not_cross_is_refused_and_can_be_changed(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.split.trigger()
    draw(window, (6600030, 99990), (6600030, 100050))
    assert not window.editing.split_tool.valid
    right_click(window, 6600050, 100060)
    assert message(window) == "Ikke delt. Linjen må slutte på grensen eller utenfor flaten"
    assert not window.workspace.session.can_undo and window.editing.split_tool.drawing
    QTest.keyClick(window.canvas, Qt.Key.Key_Backspace)
    assert len(window.editing.split_tool._points) == 1
    window.editing.undo()  # angrer punktet på linjen, ikke noe i dokumentet
    assert not window.editing.split_tool.drawing

    draw(window, (6600030, 99990))
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.editing.split_tool.drawing and window.editing.split.isChecked()
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.editing.split.isChecked() and window.canvas.mapTool() is window.editing.move_tool
    assert window.workspace.selected is not None


def test_double_click_ends_the_line(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.split.trigger()
    draw(window, (6600030, 99990), (6600030, 100110))
    QTest.mouseDClick(window.canvas.viewport(), LEFT, pos=pixel(window, 6600030, 100110))
    assert len(areas(window)) == 4


def test_several_surfaces_are_drawn_in_a_row_with_the_same_class(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    QTest.keyClick(canvas, key.Key_D)
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    assert window.editing.class_label.text() == "Nye flater blir: 11, 98, 98, 98 (Bebygd)" and not window.workspace.session.can_undo
    # To klikk er nok for en rett linje, og den kan ligge i en flate som ikke er valgt.
    draw(window, (6600080, 99990))
    move_mouse(window, (6600080, 100110))
    assert "den minste blir 11, 98, 98, 98 (Bebygd)" in message(window)
    right_click(window, 6600080, 100110)
    assert values(window, 12) == "11 98 98 98" and values(window, 5) == "21 98 98 44"
    assert "Den minste ble 11, 98, 98, 98 (Bebygd)" in message(window)
    # Arealtypen er ny i filen, og må få sin egen farge.
    assert "11" in {category.value() for category in window.workspace.layers.surfaces.renderer().categories()}
    # Klassen kan også byttes midt i en linje, og flaten som er ferdig beholder sin.
    draw(window, (6600020, 99990))
    QTest.keyClick(canvas, key.Key_1, Qt.KeyboardModifier.AltModifier)
    right_click(window, 6600020, 100110)
    new = max(areas(window))
    assert values(window, new) == "21 98 98 44" and values(window, 12) == "11 98 98 98"
    window.editing.island.trigger()
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    draw(window, (6600040, 100020), (6600040, 100040))
    right_click(window, 6600060, 100040)
    assert values(window, max(areas(window))) == "11 98 98 98"
    # Flaten og klassen er ett steg.
    for _ in range(3):
        window.editing.undo()
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    assert window.editing.new_class is None and window.editing.class_label.text() == ""
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    QTest.keyClick(canvas, key.Key_Escape)
    assert window.editing.new_class is None and window.canvas.mapTool() is window.editing.move_tool


def test_class_chosen_after_drawing_is_only_for_that_surface(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    QTest.keyClick(canvas, key.Key_D)
    draw(window, (6600080, 99990))
    right_click(window, 6600080, 100110)
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    assert values(window, 12) == "11 98 98 98" and window.editing.new_class is None
    draw(window, (6600020, 99990))
    right_click(window, 6600020, 100110)
    assert values(window, max(areas(window))) == "21 98 98 44"


def test_merge_begins_with_the_surface_under_the_pointer(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    before = window.workspace.session.document
    move_mouse(window, (6600050, 100150))
    QTest.keyClick(canvas, key.Key_S)
    assert "Flate 7" in shown(window)
    click(window, 6600020, 100180)
    assert set(areas(window)) == {5, 7}
    window.editing.undo()
    # Er en flate valgt og pekeren over naboen, vises resultatet med en gang.
    click(window, 6600050, 100030)
    move_mouse(window, (6600020, 100180))
    QTest.keyClick(canvas, key.Key_S)
    assert window.editing.merge_tool.valid and "Areal etter sammenslåing" in shown(window)
    QTest.keyClick(canvas, key.Key_Escape)
    # Fra knappen er pekeren utenfor kartet, og da velges begge med klikk.
    QTest.keyClick(canvas, key.Key_Escape)
    QgsApplication.sendEvent(canvas, QEvent(QEvent.Type.Leave))
    window.editing.merge.trigger()
    assert message(window).startswith("Klikk på flaten som skal beholde") and window.workspace.session.document is before
    click(window, 6600050, 100030)
    click(window, 6600020, 100180)
    assert set(areas(window)) == {5, 7}


def test_photo_date_is_set_on_what_is_changed(window, only_areas):
    text = only_areas.read_text(encoding="utf-8")
    dates = "..DATAFANGSTDATO 19920601\n..VERIFISERINGSDATO 19920601\n"
    only_areas.write_text(text.replace("..OBJTYPE Areal", f"{dates}..OBJTYPE Areal"), encoding="utf-8")
    assert window.open(only_areas)

    def changed():
        groups = window.workspace.session.document.by_serial.items()
        return {serial for serial, group in groups if group.values("VERIFISERINGSDATO") == ["20250614"]}

    panel = window.editing.registration
    assert not panel.use.isChecked() and not panel.edit.isEnabled()
    move_point(window, (6600060, 100099), (6600060, 100090))
    assert window.workspace.session.can_undo and changed() == set()
    panel.use.click()
    panel.edit.setDate(QDate(2025, 6, 14))
    click(window, 6600050, 100150)
    choose(window, "ARTYPE", "Ferskvann")
    assert changed() == {7}
    panel.edit.setDate(QDate(2020, 1, 1))
    move_point(window, (6600060, 100090), (6600060, 100095))
    # Bare den nye delen av grensen får datoen, som en egen grense.
    dates = {s: g.values("DATAFANGSTDATO") for s, g in window.workspace.session.document.by_serial.items() if g.name == "KURVE"}
    assert window.workspace.curve == 9  # punktet kan dras videre
    assert dates.pop(9) == ["20200101"] and set(map(tuple, dates.values())) == {("19920601",)}
    window.editing.undo()
    assert 9 not in window.workspace.session.document.by_serial

    # En ny fil kan være tegnet etter et annet bilde.
    assert window.open(only_areas)
    assert not panel.use.isChecked() and window.workspace.session.photo_date is None


def test_origin_and_method_are_set_on_what_is_changed(window, only_areas):
    text = only_areas.read_text(encoding="utf-8")
    text = text.replace("..OBJTYPE Areal", "..OPPHAV ok\n..OBJTYPE Areal")
    text = text.replace("..ARTYPE", "..KLASSIFISERINGSMETODE uOrto\n..ARTYPE")
    only_areas.write_text(text, encoding="utf-8")
    assert window.open(only_areas)
    panel = window.editing.registration

    def value(serial, name):
        return window.workspace.session.document.by_serial[serial].values(name)

    assert list(panel.choices) == ["OPPHAV", "KLASSIFISERINGSMETODE"]
    assert {choice.currentText() for choice in panel.choices.values()} == {"Behold"}
    panel.choices["OPPHAV"].setCurrentText("komm (Kommune)")
    panel.choices["KLASSIFISERINGSMETODE"].setCurrentText("sOrto (Ortofoto, sikker)")
    click(window, 6600050, 100150)
    choose(window, "ARTYPE", "Ferskvann")
    assert (value(7, "OPPHAV"), value(7, "KLASSIFISERINGSMETODE")) == (["komm"], ["sOrto"])
    assert (value(6, "OPPHAV"), value(6, "KLASSIFISERINGSMETODE")) == (["ok"], ["uOrto"])
    panel.choices["OPPHAV"].setCurrentText("Behold")
    move_point(window, (6600060, 100099), (6600060, 100090))
    assert value(1, "OPPHAV") == ["ok"]
    assert window.open(only_areas)
    assert window.workspace.session.registration == {} and len(panel.choices) == 2
    # Testfilen uten AR5-egenskaper har også flatene, men en fil uten kjent spesifikasjon har ingen valg.
    only_areas.write_text(text.replace("ArealressursFlate", "Annet"), encoding="utf-8")
    assert window.open(only_areas)
    assert panel.choices == {} and not panel.use.isEnabled()


def pull(window, start, stop, button=LEFT, keys=Qt.KeyboardModifier.NoModifier) -> None:
    """Dra med denne knappen og disse tastene nede."""
    view, none = window.canvas.viewport(), Qt.MouseButton.NoButton
    kinds, places = QEvent.Type, [QPointF(pixel(window, *place)) for place in (start, stop)]
    middle = (places[0] + places[1]) / 2
    move_mouse(window, start)  # QGIS regner midtre knapp fra stedet musen var sist
    for kind, at, cause, held in (
        (kinds.MouseButtonPress, places[0], button, button),
        (kinds.MouseMove, middle, none, button),
        (kinds.MouseMove, places[1], none, button),
        (kinds.MouseButtonRelease, places[1], button, none),
    ):
        event = QMouseEvent(kind, at, QPointF(view.mapToGlobal(at.toPoint())), cause, held, keys)
        QgsApplication.sendEvent(view, event)
    QgsApplication.processEvents()


def test_moving_the_mouse_while_clicking_draws_and_does_not_move_the_map(window):
    before = view_center(window)
    window.editing.split.trigger()
    assert "midtre museknapp" in message(window)
    pull(window, (6600050, 100010), (6600060, 100040))
    pull(window, (6600050, 100050), (6600040, 100060))
    assert view_center(window) == before
    drawn = [(point.y(), point.x()) for point in window.editing.split_tool._points]
    assert drawn == [pytest.approx(place, abs=1) for place in ((6600050, 100010), (6600050, 100050))]


@pytest.mark.parametrize(
    "button, keys",
    [(Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier), (LEFT, Qt.KeyboardModifier.ShiftModifier)],
)
def test_map_can_be_moved_while_drawing(window, button, keys):
    window.editing.split.trigger()
    draw(window, (6600050, 100010), (6600050, 100050))
    n, e = view_center(window)
    pull(window, (6600050, 100030), (6600050, 100060), button, keys)
    assert view_center(window) == (pytest.approx(n, abs=1), pytest.approx(e - 30, abs=1))
    assert len(window.editing.split_tool._points) == 2
    draw(window, (6600060, 100060))
    assert len(window.editing.split_tool._points) == 3 and window.editing.split_tool._points[2].x() == pytest.approx(100060, abs=1)


def test_part_of_a_boundary_is_drawn_again(window, only_areas):
    assert window.open(only_areas)
    before = areas(window)
    window.editing.redraw.trigger()
    # Enden festes til grensen, men ikke punktene mellom.
    draw(window, (6600000.5, 100100.5), (6600050, 100101.5), (6600080, 100120))
    move_mouse(window, (6600099.5, 100100.5))
    assert window.editing.redraw_tool.valid
    assert "Areal etter endring" in shown(window)
    assert "Flate 5: fra 10,03 daa til " in message(window) and message(window).startswith("Høyreklikk eller Enter")
    assert not window.workspace.session.can_undo
    tool = window.editing.redraw_tool
    assert tool._new.numberOfVertices() == 6 and tool._old.numberOfVertices() == 6
    draw(window, (6600099.5, 100100.5))
    right_click(window)
    assert tool._new.numberOfVertices() == tool._old.numberOfVertices() == 0

    curve = window.workspace.session.document.by_serial[1]
    assert len(curve.coordinates) == 4 and (6000, 9900) not in curve.coordinates
    assert (curve.coordinates[0], curve.coordinates[-1]) == ((0, 10000), (10000, 10000))
    # Kurve 1, 2 og 3 har de samme endene, og bare den nærmeste er endret.
    after = areas(window)
    assert after[5] + after[6] == pytest.approx(before[5] + before[6]) and after[5] > before[5]
    assert "Tegnet om kurve 1" in message(window)

    # Verktøyet er fortsatt på, så neste grense kan tegnes med en gang.
    assert window.editing.redraw.isChecked() and not window.editing.redraw_tool.drawing
    draw(window, (6600040, 100140), (6600030, 100150), (6600040, 100160))
    QTest.keyClick(window.canvas, Qt.Key.Key_Return)
    assert areas(window)[7] == pytest.approx(500, abs=10)
    window.editing.undo()
    window.editing.undo()
    assert areas(window) == before
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.editing.redraw.isChecked() and window.canvas.mapTool() is window.editing.move_tool


def test_boundary_is_crossed_and_the_right_click_ends_the_line(window, only_areas):
    """To klikk og et høyreklikk, uten å treffe grensen."""
    assert window.open(only_areas)
    window.editing.redraw.trigger()
    draw(window, (6600020, 100090), (6600040, 100115))
    end = (6600080, 100090)
    move_mouse(window, end)
    assert window.editing.redraw_tool.valid
    QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.RightButton, pos=pixel(window, *end))
    assert "Tegnet om kurve 1" in message(window) and not window.editing.redraw_tool.drawing
    points = window.workspace.session.document.by_serial[1].coordinates
    assert len(points) == 5 and (3000, 10200) not in points and (6000, 9900) not in points


def test_new_boundary_over_another_is_refused(window, only_areas):
    assert window.open(only_areas)
    window.editing.redraw.trigger()
    draw(window, (6600000, 100100), (6600050, 100150))
    move_mouse(window, (6600100, 100100))
    assert not window.editing.redraw_tool.valid
    assert "krysser" in message(window)
    draw(window, (6600100, 100100))
    right_click(window)
    assert message(window).startswith("Ikke tegnet om. ") and not window.workspace.session.can_undo
    window.editing.undo()
    window.editing.undo()
    draw(window, (6600050, 100120))
    QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.RightButton, pos=pixel(window, 6600060, 100120))
    assert message(window) == "Ikke tegnet om. Linjen må krysse eller berøre grensen to steder"
    assert len(window.editing.redraw_tool._points) == 2
    window.editing.split.setEnabled(True)
    click(window, 6600050, 100121)
    window.editing.stop_tool()
    assert not window.editing.redraw_tool.drawing


def test_new_surface_is_drawn_inside_another(window, only_areas):
    assert window.open(only_areas)
    before = areas(window)
    window.editing.island.trigger()
    draw(window, (6600010, 100010), (6600010, 100050))
    assert not window.editing.island_tool.valid
    # Linjen er rød når den krysser seg selv.
    draw(window, (6600030, 100030))
    move_mouse(window, (6600005, 100030))
    assert not window.editing.island_tool.valid and "krysser seg selv" in message(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_Backspace)
    move_mouse(window, (6600050, 100050))
    assert window.editing.island_tool.valid and {"Areal av ny flate", "Ny flate", "21 (Fulldyrka jord)"} <= set(shown(window))
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()
    draw(window, (6600050, 100050))
    right_click(window)

    after = areas(window)
    assert set(after) - set(before) == {10}
    assert after[10] == pytest.approx(800, abs=15)
    assert after[5] + after[10] == pytest.approx(before[5])
    assert message(window).startswith("Ny flate 10 er på 0,")
    # Den nye flaten er valgt, så den kan få egenskaper med en gang.
    assert window.editing.island.isChecked()
    choose(window, "ARTYPE", "Bebygd")
    assert window.workspace.session.document.by_serial[10].values("ARTYPE") == ["11"]
    assert window.workspace.session.document.by_serial[5].values("ARTYPE") == ["21"]
    window.editing.undo()
    window.editing.undo()
    assert areas(window) == before
    assert window.workspace.session.document.to_bytes() == only_areas.read_bytes()


def test_new_surface_is_drawn_across_several(window, only_areas):
    canvas, key = window.canvas, Qt.Key
    assert window.open(only_areas)
    before = areas(window)
    QTest.keyClick(canvas, key.Key_F)
    QTest.keyClick(canvas, key.Key_9, Qt.KeyboardModifier.AltModifier)
    draw(window, (6600070, 100080), (6600070, 100130), (6600090, 100130))
    move_mouse(window, (6600090, 100080))
    # Panelet viser hva som er igjen av begge flatene.
    assert {"Ny flate", "21 (Fulldyrka jord)", "30 (Skog)"} <= set(shown(window))
    assert "den nye flaten er på 1," in message(window).lower() and "blir 11, 98, 98, 98 (Bebygd)" in message(window)
    draw(window, (6600090, 100080))
    right_click(window)
    after = areas(window)
    new = max(after)
    assert after[new] == pytest.approx(1000, abs=20) and values(window, new) == "11 98 98 98"
    assert sum(after.values()) == pytest.approx(sum(before.values()))
    assert after[5] < before[5] and after[6] < before[6] and after[7] == before[7]
    window.editing.undo()
    assert areas(window) == before and window.workspace.session.document.to_bytes() == only_areas.read_bytes()


EXAMPLE = Path(__file__).parents[1] / "examples" / "ardig-smaflater" / "ardig_smaflater.py"
TRICKS = '''
from ardig.extensions import Check, Parameter, Tool, ToolResult
from ardig.sosi import Document

def crash(document, **_values):
    raise KeyError("oi")

def report(document, linje, merke):
    return ToolResult(document, (f"{len(linje) // 2} punkt, {merke}",))

def swap(document):
    """Bytter plass på en kurve og en flate."""
    groups = [group.text for group in document.groups]
    groups[4], groups[5] = groups[5], groups[4]
    return ToolResult(Document("".join(groups), document.encoding))

def which(document, kurve):
    return ToolResult(document, (f"Kurve {kurve}",))

def fragile(document, surface):
    if document.by_serial[1].coordinates[2] != (6000, 9900):
        raise ValueError("tåler ikke dette")
    return []

def register(registry):
    line = Parameter("linje", float, "linjen", count=None, pick="linje")
    registry.add_tool(Tool("krasj", "krasj alltid", crash))
    registry.add_tool(Tool("rapport", "tell punkt", report, (line, Parameter("merke", str, "et merke"))))
    registry.add_tool(Tool("bytt", "bytt om objekter", swap))
    registry.add_tool(Tool("hvilken", "vis nummeret til en kurve", which, (Parameter("kurve", int, "kurven", pick="kurve"),)))
    registry.add_check(Check("skjor", "tåler lite", fragile))
'''


def extension(window, name):
    window.settings.extensions.actions[name].trigger()
    return window.settings.extensions.form


def test_tool_from_an_extension_is_filled_in_from_the_map(window):
    assert window.settings.extensions.actions == {} and not window.settings.extensions.form.isVisible()
    assert window.settings.add_extension(EXAMPLE)
    form = extension(window, "flytt-flatepunkt")
    assert form.isVisible() and "Klikk på flaten i kartet" in shown_in(form)
    click(window, 6600050, 100030)
    assert form.fields["flate"].text() == "5" and "Klikk på stedet i kartet" in shown_in(form)
    click(window, 6600020, 100040)
    n, e = map(float, form.fields["til"].text().split())
    assert (n, e) == pytest.approx((6600020, 100040), abs=0.5)
    assert window.workspace.selected is None and len(window.settings.extensions._pick._bands) == 2
    QTest.keyClick(window.canvas, Qt.Key.Key_Return)
    point = window.workspace.session.document.by_serial[5].points[0].ne
    assert point == pytest.approx((2000, 4000), abs=50)
    assert message(window) == "Flyttet representasjonspunktet i flate 5"
    # Skjemaet er klart til neste flate.
    assert form.isVisible() and form.fields["flate"].text() == "" and window.settings.extensions._pick._bands == {}
    window.editing.undo()
    assert window.workspace.session.document.to_bytes() == FILE.read_bytes()

    # Utenfor flaten blir endringen avvist, og verdiene blir stående.
    form.fields["flate"].setText("5")
    form.fields["til"].setText("6600050 100180")
    form.start.click()
    assert "Ikke utført" in shown_in(form) and "representasjonspunktet ligger ikke inne" in shown_in(form)
    assert not window.workspace.session.can_undo and form.fields["flate"].text() == "5"
    form.fields["til"].setText("6600050")
    form.start.click()
    assert "Ny plass: skal ha 2 verdier" in shown_in(form)
    form.fields["flate"].setText("fem")
    form.start.click()
    assert "Serienummeret til flaten: " in shown_in(form)

    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not form.isVisible() and window.canvas.mapTool() is window.editing.move_tool
    extension(window, "flytt-flatepunkt")
    window.editing.redraw.trigger()
    assert not form.isVisible() and window.canvas.mapTool() is window.editing.redraw_tool
    extension(window, "flytt-flatepunkt")
    assert form.isVisible() and not window.editing.redraw.isChecked()
    assert window.open(FILE) and not form.isVisible()


def test_place_for_an_extension_is_picked_while_the_mouse_moves(window):
    assert window.settings.add_extension(EXAMPLE)
    form = extension(window, "flytt-flatepunkt")
    click(window, 6600050, 100030)
    before = view_center(window)
    pull(window, (6600020, 100040), (6600025, 100060), keys=Qt.KeyboardModifier.ShiftModifier)
    assert view_center(window) != before and form.fields["til"].text() == ""
    before = view_center(window)
    pull(window, (6600020, 100040), (6600025, 100060))
    assert view_center(window) == before
    assert tuple(map(float, form.fields["til"].text().split())) == pytest.approx((6600020, 100040), abs=0.5)


def shown_in(form) -> str:
    return "\n".join(label.text() for label in form.findChildren(QLabel) if label.isVisible())


def test_extensions_that_misbehave_do_not_stop_the_window(window, tmp_path):
    file = tmp_path / "triks.py"
    file.write_text(TRICKS, encoding="utf-8")
    assert window.settings.add_extension(file)
    form = extension(window, "krasj")
    form.start.click()
    assert "Verktøyet krasj feilet: KeyError('oi')" in shown_in(form)

    form = extension(window, "rapport")
    draw(window, (6600010, 100010), (6600020, 100020), (6600020, 100040))
    assert len(form.fields["linje"].text().split()) == 6
    right_click(window)
    form.fields["merke"].setText("to ord")
    form.start.click()
    assert "3 punkt, to ord" in shown_in(form) and not window.workspace.session.can_undo

    form = extension(window, "hvilken")
    click(window, 6600050, 100050)
    assert message(window) == "Klikk på en grense" and form.fields["kurve"].text() == ""
    click(window, 6600050, 100000)
    form.start.click()
    assert "Kurve 2" in shown_in(form)

    before = areas(window)
    extension(window, "bytt")
    form.start.click()
    assert window.workspace.session.can_undo and "Utført" in shown_in(form)
    assert areas(window) == before and window.workspace.layers.curves.featureCount() == 4
    window.editing.undo()
    assert areas(window) == before and window.workspace.layers.curves.featureCount() == 4
    window.editing.stop_tool()

    # En kontroll som krasjer avviser endringen, og vinduet lever videre.
    move_point(window, (6600060, 100099), (6600060, 100090))
    assert "Kontrollen skjor feilet" in message(window) and areas(window) == before


def test_added_extensions_are_remembered(window, monkeypatch, tmp_path):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[2]))
    assert not window.settings.add_extension(tmp_path / "mangler.py")
    assert window.settings.add_extension(EXAMPLE) and not window.settings.add_extension(EXAMPLE)
    assert "filen finnes ikke" in errors[0] and "finnes fra før" in errors[1]
    texts = [action.text() for action in window.settings.extensions.menu.actions()]
    assert "Flytt representasjonspunktet i en flate" in texts and "Fjern ardig_smaflater.py" in texts

    other = Window()
    assert set(other.settings.extensions.actions) == {"flytt-flatepunkt"}
    assert not other.settings.extensions.actions["flytt-flatepunkt"].isEnabled()
    assert "utvidelse/flytt-flatepunkt" in other.settings.shortcuts.commands
    other.settings.extensions.remove(str(EXAMPLE))
    assert other.settings.add_extension(EXAMPLE)  # den er fortsatt lastet, og skal bare huskes igjen
    other.settings.extensions.remove(str(EXAMPLE))
    other.dispose()
    other.deleteLater()
    third = Window([EXAMPLE])  # som --plugin, uten å bli husket
    assert set(third.settings.extensions.actions) == {"flytt-flatepunkt"}
    third.dispose()
    third.deleteLater()
    assert Window().settings.extensions.actions == {}


def test_nothing_is_loaded_without_a_yes(window, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Cancel)
    monkeypatch.setattr("ardig.gui.settings.module.QFileDialog.getOpenFileName", lambda *args: pytest.fail("spurte om fil"))
    window.settings.extensions.add_requested.emit()
    assert window.settings.extensions.actions == {}


def answer(monkeypatch, text: str) -> list[str]:
    """Svar på spørsmålet om sikkerhetskopien med denne knappen. Listen får spørsmålene."""
    asked = []

    def choose(box):
        asked.append(box.text() + box.informativeText())
        next(button for button in box.buttons() if button.text() == text).click()

    monkeypatch.setattr(QMessageBox, "exec", choose)
    return asked


def names(folder: Path, kind: str) -> list[str]:
    return sorted(file.name for file in folder.glob(f"*.{kind}"))


def test_backup_follows_the_changes_until_they_are_saved(window, backups, tmp_path):
    assert not backups.exists() and not window.files.backup.write()
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert window.files.backup._timer.isActive() and window.files.backup.write()
    (copy,) = backups.glob("*.sos")
    assert copy.read_bytes() == window.workspace.session.document.to_bytes() != FILE.read_bytes()
    move_point(window, (6600060, 100080), (6600060, 100090))
    window.files.backup._timer.timeout.emit()
    assert copy.read_bytes() == window.workspace.session.document.to_bytes()
    window.editing.undo()
    window.editing.undo()
    assert list(backups.iterdir()) == [] and not window.files.backup._timer.isActive()
    window.editing.redo()
    assert window.files.backup.write() and window.files.save_to(tmp_path / "ny.sos")
    assert list(backups.iterdir()) == []


def test_abandoned_backup_can_be_restored(window, backups, monkeypatch):
    move_point(window, (6600060, 100099), (6600060, 100080))
    window.files.backup.write()
    content = window.workspace.session.document.to_bytes()
    asked = answer(monkeypatch, "Hent fram")
    # Kopien til et vindu som er i gang blir ikke tilbudt.
    assert not window.offer_backups() and asked == []
    (old,) = names(backups, "sos")
    window.files.backup.release()
    other = Window()
    assert other.offer_backups()
    assert "to_flater.sos" in asked[0] and str(FILE) in asked[0]
    assert other.workspace.session.document.to_bytes() == content and other.isWindowModified()
    (new,) = names(backups, "sos")
    assert new != old and (backups / new).read_bytes() == content
    other.dispose()  # uten et svar fra brukeren blir kopien liggende
    other.deleteLater()
    assert names(backups, "sos") == [new] and len(backup.abandoned()) == 1


def test_abandoned_backup_can_wait_or_be_deleted(window, backups, monkeypatch):
    move_point(window, (6600060, 100099), (6600060, 100080))
    window.files.backup.write()
    window.files.backup.release()
    (backups / "halv.json").write_text("{", encoding="utf-8")
    asked = answer(monkeypatch, "Spør igjen senere")
    assert not window.offer_backups() and len(asked) == 1 and len(names(backups, "sos")) == 1
    asked = answer(monkeypatch, "Slett kopien")
    assert not window.offer_backups() and len(asked) == 1 and names(backups, "sos") == []


def test_broken_backup_is_kept(window, backups, monkeypatch):
    move_point(window, (6600060, 100099), (6600060, 100080))
    window.files.backup.write()
    window.files.backup.release()
    (copy,) = backups.glob("*.sos")
    copy.write_bytes(b"ikke SOSI")
    answer(monkeypatch, "Hent fram")
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[2]))
    assert not window.offer_backups() and "TEGNSETT" in errors[0] and copy.exists()


def test_backup_survives_a_crash(application, backups):
    # På Windows rydder os._exit opp i bibliotekene, og kan bli stående mens kartet tegnes. Det gjør ikke et krasj.
    script = f"""
import faulthandler, os, signal, sys
faulthandler.dump_traceback_later(45)  # viser hvor det står, hvis det henger
sys.path[:0] = {[str(FILE.parents[1]), str(FILE.parents[2] / "src")]!r}
from pathlib import Path
import test_gui
from ardig.gui.files import backup
from ardig.gui.window import Window
backup.backup_folder = lambda: Path({str(backups)!r})
app = test_gui.QgsApplication([], True)
app.initQgis()
window = Window()
window.open(test_gui.FILE)
window.workspace.select(window.workspace.layers.surface_at(test_gui.QgsPointXY(100030, 6600050)))
window.editing.change_properties([{{"ARTYPE": "22"}}])
window.files.backup.write()
os.kill(os.getpid(), signal.SIGTERM)
"""
    subprocess.run([sys.executable, "-c", script], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=60)
    (found,) = backup.abandoned()
    assert found.file == FILE and b"..ARTYPE 22" in found.document.read_bytes()
    found.release()


def test_failed_backup_is_reported_once(window, backups):
    backups.write_text("ikke en mappe", encoding="utf-8")
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert not window.files.backup.write() and "Sikkerhetskopien ble ikke skrevet" in message(window)
    window.statusBar().clearMessage()
    assert not window.files.backup.write() and message(window) == ""


def test_closing_without_saving_removes_the_backup(window, backups, monkeypatch):
    move_point(window, (6600060, 100099), (6600060, 100080))
    window.files.backup.write()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Cancel)
    assert not window.close() and len(names(backups, "sos")) == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Discard)
    assert window.close() and list(backups.iterdir()) == []


def remarks(window) -> list[str]:
    items = window.control.remarks.list
    return [items.item(row).text().split(":")[0] for row in range(items.count())]


def test_remarks_are_listed_and_can_be_visited(window):
    panel = window.control.remarks
    assert remarks(window) == ["5", "6", "7"] and panel._title.text() == "3 flater"
    groups = window.workspace.session.document.groups
    assert {int(serial) for serial in remarks(window)} == {groups[i].serial for i in window.workspace.layers.remarks}
    visited = []
    for _ in range(len(remarks(window)) + 1):
        window.control.next_remark.trigger()
        visited.append(str(groups[window.workspace.selected].serial))
        assert panel.list.currentItem().text().startswith(visited[-1])
        assert window.canvas.extent().contains(window.workspace.layers.outline(window.workspace.selected).boundingBox())
        assert round(window.canvas.scale()) >= 1000
    assert visited == [*remarks(window), remarks(window)[0]]
    window.control.previous_remark.trigger()
    assert str(groups[window.workspace.selected].serial) == remarks(window)[-1]

    row = remarks(window).index("7")
    QTest.mouseClick(panel.list.viewport(), LEFT, pos=panel.list.visualItemRect(panel.list.item(row)).center())
    assert groups[window.workspace.selected].serial == 7 and window.workspace.outline.isVisible()
    window.editing.merge.trigger()
    window.control.next_remark.trigger()
    assert not window.editing.merge.isChecked()
    assert window.settings.shortcuts.current()["neste_merknad"] == "F8"


@pytest.fixture
def farm(tmp_path) -> Path:
    """Tre jorder og et skogholt ved siden av hverandre, fra vest mot øst."""
    kinds = {11: "21 98 98 44", 12: "22 98 98 44", 13: "30 31 13 44", 14: "23 39 98 44"}
    names = ("ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF")
    text = FILE.read_text("utf-8").split(".KURVE 1:")[0].replace("6600100 100200", "6600100 100400")
    for number in range(5):
        east = number * 10000
        text += f".KURVE {number + 1}:\n..OBJTYPE ArealressursGrense\n..NØ\n0 {east} ...KP 1\n10000 {east} ...KP 1\n"
    for number in range(4):
        for row, north in enumerate((0, 10000)):
            ends = f"{north} {number * 10000} ...KP 1\n{north} {number * 10000 + 10000} ...KP 1\n"
            text += f".KURVE {21 + 10 * row + number}:\n..OBJTYPE ArealressursGrense\n..NØ\n{ends}"
    for number, (serial, codes) in enumerate(kinds.items()):
        values = "".join(f"..{name} {code}\n" for name, code in zip(names, codes.split()))
        refs = f":{number + 1} :{31 + number} :-{number + 2} :-{21 + number}"
        text += f".FLATE {serial}:\n..OBJTYPE ArealressursFlate\n{values}..REF {refs}\n..NØ\n5000 {number * 10000 + 5000}\n"
    path = tmp_path / "gard.sos"
    path.write_text(text + ".SLUTT\n", encoding="utf-8")
    return path


def tabs(window) -> list[str]:
    bar = tab_bar(window)
    return [bar.tabText(number).replace("\n", ": ") for number in range(bar.count())]


def tab_bar(window) -> QTabBar:
    QTest.qWait(50)
    return next(bar for bar in window.findChildren(QTabBar) if bar.isVisible())


def in_front(widget) -> bool:
    """Om panelet synes. Qt sier at fanene bak også er synlige."""
    QTest.qWait(20)
    return not widget.visibleRegion().isEmpty()


def test_the_tab_follows_what_the_user_does(window, farm):
    assert window.open(farm)
    assert in_front(window.workflow.worklist_panel) and tabs(window)[:2] == ["Arbeidsliste: ingen", "Skanning: ikke startet"]
    window.workflow.worklist_panel.suggestion.click()
    window.workflow.forward.trigger()
    assert tabs(window)[0] == "Arbeidsliste: 2 av 3"
    window.workflow.scan_action.trigger()
    assert in_front(window.workflow.scan_panel) and not in_front(window.workflow.worklist_panel)
    window.workflow.scan_action.trigger()
    window.control.next_remark.trigger()
    assert in_front(window.control.remarks) and tabs(window)[2] == f"Merknader: {window.control.remarks.count or 'ingen'}"
    window.workflow.forward.trigger()
    assert in_front(window.workflow.worklist_panel)
    tab_bar(window).setCurrentIndex(1)
    assert in_front(window.workflow.scan_panel)


def test_settings_are_one_line_that_shows_what_applies(window):
    registration = window.editing.registration_fold
    assert (registration.summary, window.settings.panels.of(window.maps.background).status) == ("av", "ingen")
    window.editing.use_photo_date(date(2024, 5, 15))
    assert registration.summary == "fotodato 15.05.2024" and not window.editing.registration.isVisible()
    registration.header.click()
    assert window.editing.registration.isVisible()
    assert window.open(FILE) and registration.summary == "av"


@pytest.mark.parametrize("theme_changes", [0, 1])
def test_the_side_panel_is_never_wider_than_its_place(window, theme_changes):
    window.editing.use_photo_date(date(2024, 5, 15))
    for _ in range(theme_changes):
        window.settings._switch_theme()
    window.editing.registration_fold.header.click()
    QTest.qWait(50)
    for panel in window.settings.panels.all.values():
        inside = panel.content.parentWidget()
        assert panel.content.width() <= inside.width() <= panel.width()
        assert panel.mapTo(window, QPoint(panel.width(), 0)).x() <= window.width()


def test_the_photo_date_is_visible_in_a_low_window(window):
    window.editing.use_photo_date(date(2024, 5, 15))
    window.resize(1000, 600)
    QTest.qWait(50)
    header = window.editing.registration_fold.header
    assert header.visibleRegion().boundingRect().size() == header.size()
    height = window.height()
    header.click()
    QTest.qWait(50)
    assert window.height() == height and window.editing.registration.use.visibleRegion().boundingRect().height() > 0


def test_the_legend_is_shown_on_the_map(window):
    assert not window.view.legend.isVisible()
    window.view.legend_action.trigger()
    box = window.view.legend_box
    assert window.view.legend.isVisible() and window.canvas.rect().contains(box.geometry())
    assert QgsSettings().value("ardig/tegnforklaring", False, type=bool)


def test_the_whole_map_is_scanned(window, farm, tmp_path):
    assert window.open(farm)
    panel = window.workflow.scan_panel
    assert not in_front(panel)
    window.canvas.zoomScale(700)
    click(window, 6600050, 100150)
    window.workflow.scan_action.trigger()
    # Ingen flate er valgt lenger, for den kan ligge utenfor ruten.
    assert panel.overview.isVisible() and window.workspace.chosen == [] and message(window).startswith("Skanner i 1:700. 0 %")
    first = window.canvas.extent()
    assert first.xMinimum() <= 100001 and first.yMaximum() >= 6600099
    QTest.keyClick(window.canvas, Qt.Key.Key_F7)
    share = window.workflow.scan.share
    assert 0 < share < 1 and window.canvas.extent().center() != first.center()

    # Et nærmere blikk endrer ikke målestokken for den neste ruten, og å zoome ut gjør ikke alt sett.
    window.canvas.zoomScale(5000)
    window.workflow.forward.trigger()
    assert window.workflow.scan.share < 1 and window.canvas.scale() == pytest.approx(700, rel=0.01)
    window.workflow.back.trigger()
    assert window.workflow.scan.share == share
    window.workflow.back.trigger()
    assert window.workflow.scan.share == 0 and window.canvas.extent().center().x() == pytest.approx(first.center().x(), abs=0.5)
    window.workflow.back.trigger()
    assert message(window) == "Dette er den første ruten"

    window.workflow.forward.trigger()
    window.workflow.scan_action.trigger()
    assert not window.workflow.scan_action.isChecked() and "avsluttet" in message(window)
    assert window.open(farm) and not panel.overview.isHidden() and window.workflow.scan.share == share
    window.canvas.zoomScale(600)
    window.workflow.scan_action.trigger()
    window.canvas.zoomScale(500)
    window.workflow.scan_action.trigger()
    assert window.workflow.scan_action.isChecked() and message(window).startswith("Skanner i 1:500")
    for _ in range(100):
        if window.workflow.scan_action.isChecked():
            window.workflow.forward.trigger()
    assert message(window) == panel.status.text() == "Hele kartet er sett"
    QTest.mouseClick(panel.overview, LEFT, pos=panel.overview.rect().center())
    assert window.canvas.extent().center().x() == pytest.approx(100200, abs=5)


def test_the_list_follows_changes(window, only_areas):
    assert window.open(only_areas)
    before = remarks(window)
    window.workspace.select(window.workspace.layers.surface_at(QgsPointXY(100150, 6600050)))
    window.editing.change_properties([{"ARTYPE": "12", "ARTRESLAG": "98", "ARSKOGBON": "98", "ARGRUNNF": "98"}])
    changed = remarks(window)
    window.editing.change_properties([{"ARTYPE": "60", "ARTRESLAG": "39", "ARSKOGBON": "11", "ARGRUNNF": "44"}])
    # Et brudd på en regel står foran de veiledende merknadene.
    assert remarks(window)[0] == "7" and "ikke lovlig" in window.control.remarks.list.item(0).text()
    window.editing.undo()
    assert remarks(window) == changed
    window.editing.undo()
    assert remarks(window) == before


def test_opening_a_file_while_drawing(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    window.editing.split.trigger()
    draw(window, (6600030, 99990))
    assert window.open(FILE)
    assert not window.editing.split.isChecked() and not window.editing.split_tool.drawing
    assert window.canvas.mapTool() is window.editing.move_tool


def color_at(window, n, e) -> tuple[int, int, int]:
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    QgsApplication.processEvents()
    color = window.canvas.grab().toImage().pixelColor(pixel(window, n, e))
    return color.red(), color.green(), color.blue()


def test_area_labels_can_be_hidden(window):
    assert window.workspace.layers.surfaces.labelsEnabled()
    window.view.labels.trigger()
    assert not window.workspace.layers.surfaces.labelsEnabled()
    assert window.open(FILE)
    assert not window.workspace.layers.surfaces.labelsEnabled()


def test_vertices_can_be_hidden_and_still_dragged(window):
    vertex, white = (6600060, 100099), (255, 255, 255)
    window.view.remarks.setChecked(False)  # omrisset ligger over punktene
    window.view.remarks_changed()
    assert color_at(window, *vertex) == white
    window.view.vertices.trigger()
    assert color_at(window, *vertex) != white
    assert window.open(FILE)
    assert color_at(window, *vertex) != white
    move_point(window, vertex, (6600060, 100080))
    assert window.workspace.session.can_undo
    window.view.vertices.trigger()
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)  # den valgte grensen ligger over punktene
    assert color_at(window, 6600060, 100080) == white


def test_old_drawing_does_not_replace_a_changed_layer(window):
    vertex, white = (6600060, 100099), (255, 255, 255)
    window.view.remarks.setChecked(False)
    window.view.remarks_changed()
    assert color_at(window, *vertex) == white
    canvas, drawn = window.canvas, []
    canvas.mapCanvasRefreshed.connect(lambda: drawn.append(True))
    canvas.clearCache()
    canvas.refresh()
    while not canvas.isDrawing():
        QgsApplication.processEvents()
    window.view.vertices.trigger()
    # Uten hendelser fra klokker blir den gamle tegningen ferdig før den nye kan begynne.
    drawn.clear()
    limit = time.monotonic() + 10
    while not drawn and time.monotonic() < limit:
        QgsApplication.sendPostedEvents()
        time.sleep(0.001)
    assert drawn
    assert color_at(window, *vertex) != white
    # Laget skal ikke bli tegnet om og om igjen. Kartet kan tegnes av andre grunner, som ny størrelse.
    again = []
    window.workspace.layers.curves.repaintRequested.connect(lambda *_: again.append(True))
    QTest.qWait(200)
    assert not again


def test_a_change_after_an_aborted_drawing_is_drawn_twice(window):
    """Den avbrutte kan bli ferdig etter at laget er endret, også når en nyere er ferdig før det."""
    canvas, curves, drawn = window.canvas, window.workspace.layers.curves, []
    canvas.mapRefreshCanceled.emit()
    color_at(window, 6600060, 100099)  # en nyere tegning blir ferdig
    curves.repaintRequested.connect(lambda *_: drawn.append(True))
    curves.triggerRepaint()
    color_at(window, 6600060, 100099)
    assert len(drawn) == 2
    QTest.qWait(200)
    assert len(drawn) == 2


def press(edit, key, modifier=Qt.KeyboardModifier.NoModifier) -> None:
    edit.setFocus()
    QTest.keyClick(edit, key, modifier)


def test_shortcuts_run_the_actions(window):
    QTest.keyClick(window, Qt.Key.Key_P)
    assert not window.view.vertices.isChecked()
    assert window.view.vertices.toolTip().endswith("(P)")
    move_point(window, (6600060, 100099), (6600060, 100080))
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert not window.workspace.session.can_undo


def test_shortcuts_can_be_changed_and_are_remembered(window):
    dialog = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    dialog.show()
    press(dialog.edits["punkter"], Qt.Key.Key_G)
    press(dialog.edits["punkter"], Qt.Key.Key_F10)  # det siste trykket gjelder
    assert dialog.chosen()["punkter"] == "F10"
    dialog.save_button.click()
    assert not dialog.isVisible()
    QTest.keyClick(window, Qt.Key.Key_P)
    assert window.view.vertices.isChecked()
    QTest.keyClick(window, Qt.Key.Key_F10)
    assert not window.view.vertices.isChecked()

    again = Window()
    assert again.view.vertices.shortcut().toString() == "F10"
    assert again.view.labels.shortcut().toString() == "A"
    again.dispose()


def test_key_field_takes_combinations(application):
    edit, mod = KeyEdit(), Qt.KeyboardModifier
    for key, held, expected in (
        (Qt.Key.Key_D, mod.ControlModifier | mod.ShiftModifier, "Ctrl+Shift+D"),
        (Qt.Key.Key_D, mod.ShiftModifier, "Shift+D"),
        (Qt.Key.Key_F5, mod.ShiftModifier, "Shift+F5"),
        (Qt.Key.Key_Plus, mod.ControlModifier | mod.KeypadModifier, "Ctrl++"),
        (Qt.Key.Key_Control, mod.ControlModifier, "Ctrl++"),  # bare Ctrl endrer ingenting
    ):
        QTest.keyClick(edit, key, held)
        assert edit.keySequence().toString() == expected


def test_a_shortcut_cannot_be_used_twice(window):
    dialog = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    dialog.show()
    press(dialog.edits["punkter"], Qt.Key.Key_M)
    assert dialog.problem.text() == "M er valgt for både Punkter og Merknader."
    dialog.accept()
    assert dialog.isVisible() and not dialog.save_button.isEnabled()
    press(dialog.edits["punkter"], Qt.Key.Key_Escape)
    assert dialog.problem.text().startswith("Esc kan ikke velges")
    dialog.reset_button.click()
    assert dialog.save_button.isEnabled() and dialog.chosen()["punkter"] == "P"
    dialog.reject()
    assert window.view.vertices.shortcut().toString() == "P"


def test_saved_shortcuts_survive_missing_extensions_and_new_defaults(window):
    settings = QgsSettings()
    settings.setValue(SETTING, '{"utvidelse": "F9", "punkter": "A"}')
    current = window.settings.shortcuts.current()
    assert current["punkter"] == "A" and current["arealtall"] == ""
    window.settings.shortcuts.save(current)
    assert '"utvidelse": "F9"' in settings.value(SETTING)
    settings.setValue(SETTING, "ikke json")
    assert window.settings.shortcuts.current()["punkter"] == "P"


def item_named(panel, name):
    (item,) = panel._list.findItems(name, Qt.MatchFlag.MatchExactly)
    return item


def add_tiles(panel, server):
    tiles = f"crs=EPSG:25833&format=image/png&layers=topograatone&styles=default&tileMatrixSet=utm33n&url={server}"
    panel.add("Gråtonekart", f"{tiles}/WMTSCapabilities.xml")


def test_tiles_lie_under_the_surfaces(window, server):
    panel = window.maps.background
    assert panel.layers == [] and window.workspace.layers.surfaces.opacity() == 1
    add_tiles(panel, server)
    assert message(window) == "Viser Gråtonekart"
    assert window.canvas.layers()[-1].crs().authid() == "EPSG:25833"
    assert window.workspace.layers.surfaces.opacity() == pytest.approx(0.4)
    assert color_at(window, 6600130, 100100) == WMTS_COLOR
    panel._opacity.setValue(0)
    assert color_at(window, 6600080, 100030) == WMTS_COLOR

    # Kartet er på igjen neste gang en fil åpnes.
    assert window.open(FILE)
    assert len(panel.layers) == 1
    item_named(panel, "Gråtonekart").setCheckState(Qt.CheckState.Unchecked)
    assert window.workspace.layers.surfaces.opacity() == 1
    assert len(window.canvas.layers()) == 11


def test_the_old_kartverket_maps_are_gone_from_a_saved_list(window):
    settings, old = QgsSettings(), ["Kartverket, gråtone", "Kartverket, farger"]
    assert window.maps.background._list.count() == 5  # Filen, de to høydemodellene, Økonomisk kartverk og Norge i bilder.
    settings.setValue(background.SOURCES, json.dumps([["Mitt kart", "url=mitt", "wms", ""], ["Eldre", "url=eldre"]]))
    settings.setValue(background.VISIBLE, json.dumps([old[1], "url=mitt"]))
    settings.setValue(background.ORDER, json.dumps(["url=mitt", old[0], "Flatene i filen", old[1], "Norge i bilder", "url=eldre"]))
    panel = background.BackgroundPanel(window.canvas)
    assert [(source.name, on) for source, on in panel._sources()] == [
        ("Mitt kart", True), ("Flatene i filen", True), ("Terrengmodell (DTM)", False), ("Overflatemodell (DOM)", False),
        ("Økonomisk kartverk", False), ("Norge i bilder", False), ("Eldre", False)
    ]


def test_only_the_boundaries_are_left_with_one_key(window, server):
    add_tiles(window.maps.background, server)
    inside, boundary = (6600080, 100030), (6600000, 100030)
    assert color_at(window, *inside) != WMTS_COLOR
    before = [layer.id() for layer in window.canvas.layers()]
    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert window.view.plain.isChecked() and window.view.plain.toolTip().endswith("(B)")
    assert color_at(window, *inside) == WMTS_COLOR
    # Streken er rundt én piksel bred, og kantutjevningen kan dele den på to.
    assert max(color_at(window, *boundary)) <= 0.6 * max(WMTS_COLOR)
    assert window.workspace.layers.curves.renderer().symbol().color().getRgb()[:3] == (0, 0, 0)
    assert not any(action.isEnabled() for action in (window.view.labels, window.view.vertices, window.view.remarks))
    assert [window.view.legend.item(i).text() for i in range(window.view.legend.count())] == ["Grense"]

    # Flatene kan fortsatt velges og endres, og blir ikke synlige av det.
    click(window, *inside)
    assert "Flate 5" in shown(window)
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert "Berørte flater: 5, 6" in message(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert color_at(window, *inside) == WMTS_COLOR

    QTest.keyClick(window.canvas, Qt.Key.Key_B)
    assert [layer.id() for layer in window.canvas.layers()] == before
    assert color_at(window, *inside) != WMTS_COLOR and window.view.labels.isEnabled()


def test_the_next_file_also_shows_only_the_boundaries(window):
    window.view.plain.trigger()
    assert window.open(FILE)
    assert [layer.name() for layer in window.canvas.layers()] == ["Grenser"]
    assert window.canvas.canvasColor().name() == style.FYSAK_CANVAS
    window.view.plain.trigger()
    assert window.canvas.canvasColor().name() == window.settings.theme.canvas


def test_wms_is_added_from_the_dialog_in_qgis(window, server):
    settings = QgsSettings()
    for key in ("qgis/connections-wms/Test/url", "connections/ows/items/wms/connections/items/Test/url"):
        settings.setValue(key, f"{server}/wms?")  # QGIS 3.34, og nyere
    panel = window.maps.background
    panel.choose()
    dialog = panel.dialog
    dialog.findChild(QComboBox, "cmbConnections").setCurrentText("Test")
    dialog.findChild(QPushButton, "btnConnect").click()
    tree = dialog.findChild(QTreeWidget, "lstLayers")
    root = tree.topLevelItem(0)
    tree.setCurrentItem(root.child(0) if root.childCount() else root)
    dialog.addButtonClicked()
    assert [layer.name() for layer in panel.layers] == ["Grønt kart"]
    assert color_at(window, 6600130, 100100) == WMS_COLOR
    dialog.close()

    again = background.BackgroundPanel(window.canvas)
    assert [source.name for source, on in again._sources() if on and source.uri] == ["Grønt kart"]
    panel._list.setCurrentRow(0)
    assert not panel._remove.isEnabled()
    panel._list.setCurrentItem(item_named(panel, "Grønt kart"))
    panel._remove.click()
    assert panel.layers == [] and "Grønt" not in settings.value(background.SOURCES)


def test_a_service_that_fails_is_reported(window, server):
    window.maps.background.add("Borte", f"crs=EPSG:25833&format=image/png&layers=x&styles=&url={server}/borte")
    assert message(window).startswith("Borte kunne ikke hentes. ")
    assert window.maps.background.layers == []
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert window.workspace.session.can_undo


def test_images_that_fail_are_reported(window, server):
    window.maps.background.add("Tom", f"crs=EPSG:25833&format=image/png&layers=gronn&styles=feil&url={server}/wms")
    window.canvas.refresh()
    window.canvas.waitWhileRendering()
    QTest.qWait(300)
    assert message(window) == "Bakgrunnskartet mangler bilder her. Sjekk nettet og tilgangen til tjenesten"


def nib_item(panel):
    return item_named(panel, "Norge i bilder")


def fill_in(monkeypatch, *attempts, remember=True):
    """Svar på innloggingen når den dukker opp. Gir meldingene den viste."""
    errors = []

    def run(dialog):
        dialog.remember.setChecked(remember)
        for user, password in attempts:
            dialog.user.setText(user)
            dialog.password.setText(password)
            dialog.accept_button.click()
            errors.append(dialog.error.text())
        if dialog.result() != dialog.DialogCode.Accepted:
            dialog.reject()
        return dialog.result()

    monkeypatch.setattr(nib.LoginDialog, "exec", run)
    return errors


def settings_text() -> str:
    settings = QgsSettings()
    return " ".join(str(settings.value(key)) for key in settings.allKeys())


def test_norge_i_bilder_asks_for_geoid_and_shows_the_images(window, aerial, monkeypatch):
    errors = fill_in(monkeypatch, ("", ""), (USER, "feil"), (USER, PASSWORD))
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    assert errors[:2] == ["Fyll inn både GeoID og passord", "Feil GeoID eller passord"]
    assert [layer.name() for layer in aerial.layers] == ["Norge i bilder"]
    assert color_at(window, 6600130, 100100) == NIB_COLOR

    # Verken passord eller token ligger åpent i innstillingene.
    assert PASSWORD not in settings_text() and aerial.login._token not in settings_text()

    # Neste gang er innloggingen husket.
    fill_in(monkeypatch)
    again = background.BackgroundPanel(window.canvas)
    again.open(window.workspace.layers.surfaces.crs())
    assert [layer.name() for layer in again.layers] == ["Norge i bilder"]


def test_cancelled_login_leaves_the_images_off(aerial, monkeypatch):
    fill_in(monkeypatch)
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    assert nib_item(aerial).checkState() == Qt.CheckState.Unchecked
    assert aerial.layers == []


def test_login_is_only_saved_when_asked(aerial, monkeypatch):
    fill_in(monkeypatch, (USER, PASSWORD), remember=False)
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    assert len(aerial.layers) == 1
    assert QgsApplication.authManager().configIds() == []
    assert not nib.NibLogin().known


def test_forgotten_login_is_deleted(aerial, monkeypatch):
    fill_in(monkeypatch, (USER, PASSWORD))
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    assert len(QgsApplication.authManager().configIds()) == 1
    monkeypatch.setattr(nib.LoginDialog, "exec", lambda dialog: (dialog.forget_button.click(), dialog.result())[1])
    aerial.log_in()
    assert QgsApplication.authManager().configIds() == []
    assert aerial.layers == [] and not aerial.login.known


def test_a_token_that_stops_working_is_renewed(window, server, aerial, monkeypatch):
    # Klokken teller fra maskinen ble startet, og kontrollen skal virke fra første sekund.
    monkeypatch.setattr(background.time, "monotonic", lambda: 5.0)
    fill_in(monkeypatch, (USER, PASSWORD))
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    old = aerial.login._token
    urllib.request.urlopen(f"{server}/gamle-token").close()
    center = window.canvas.extent().center()
    window.canvas.setCenter(QgsPointXY(center.x() + 20000, center.y()))  # fliser som ikke er hentet før
    window.canvas.refresh()
    for _ in range(50):
        QTest.qWait(100)
        if aerial.login._token != old:
            break
    assert aerial.login._token != old
    assert len(aerial.layers) == 1
    QTest.qWait(200)
    window.canvas.setCenter(center)
    assert color_at(window, 6600130, 100100) == NIB_COLOR


def test_rejected_password_is_not_tried_again(server, aerial, monkeypatch):
    fill_in(monkeypatch, (USER, PASSWORD), remember=False)
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    aerial.login._password = "byttet"
    aerial.renew_token()
    assert aerial.layers == [] and nib_item(aerial).checkState() == Qt.CheckState.Unchecked
    assert not aerial.login.known


def test_background_needs_a_known_coordinate_system(window, tmp_path):
    path = tmp_path / "lokalt.sos"
    path.write_bytes(FILE.read_bytes().replace(b"KOORDSYS 23", b"KOORDSYS 99"))
    assert window.open(path)
    assert "Kartlag krever" in message(window)
    assert not window.maps.background._add.isEnabled()


def test_starts_from_an_unpacked_folder(tmp_path):
    # Som på Windows, der QGIS bytter ut PYTHONPATH og mappen er en annen.
    script = Path(__file__).parent.parent / "src" / "start_ardig.py"
    code = (
        "import runpy, sys; from qgis.PyQt.QtCore import QTimer; import qgis.core as core;"
        "run = core.QgsApplication.exec;"
        "core.QgsApplication.exec = lambda *a: (QTimer.singleShot(200, core.QgsApplication.quit), run())[1];"
        f"sys.argv = ['x', {str(FILE)!r}]; runpy.run_path({str(script)!r}, run_name='__main__')"
    )
    paths = os.pathsep.join(p for p in sys.path if p and Path(p) != script.parent)
    env = {**os.environ, "PYTHONPATH": paths, "QGIS_CUSTOM_CONFIG_PATH": str(tmp_path)}
    result = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr


def test_opening_another_file_releases_the_first(window):
    first = weakref.ref(window.workspace.session.document)
    assert window.open(FILE)
    delete_now()
    gc.unfreeze()
    gc.collect()
    assert first() is None
    assert gc.isenabled()


EDGE = Path(__file__).parent.parent / "examples" / "ardig-kantfolging" / "ardig_kantfolging.py"


def test_boundary_follows_the_edge_in_the_visible_map(window, server):
    assert window.settings.add_extension(EDGE)
    form = extension(window, "følg-kant")
    draw(window, (6600000, 100100), (6600050, 100106))
    assert "Slå på et flybilde" in shown_in(form)
    QTest.keyClick(window.canvas, Qt.Key.Key_Backspace)
    window.maps.background.add("Skille", f"crs=EPSG:25833&format=image/png&layers=kant&styles=&url={server}/wms")
    # Et klikk nær den gamle grensen skal ikke bli trukket til den.
    draw(window, (6600050, 100106), (6600100, 100100))
    pick = window.settings.extensions._pick
    assert "fra 3 klikk" in shown_in(form) and {" ny", " gammel"} < pick._bands.keys()
    assert not window.workspace.session.can_undo
    right_click(window)
    assert window.workspace.session.can_undo and pick._bands == {} and form.isVisible()
    document = window.workspace.session.document
    world = [document.to_world(ne) for ne in document.by_serial[1].coordinates]
    for n, e in world:
        assert float(e) == pytest.approx(100100 + 6 * sin(pi * (float(n) - 6600000) / 100), abs=1.2)
    assert len(world) > 3

    result = window.workspace.session.run("mål-kanter", {})
    assert window.workspace.session.document is document
    assert "21 mot 30: 1 grenser" in result.messages[1] + result.messages[2] + result.messages[-1]
    window.editing.undo()
    assert window.workspace.session.document.to_bytes() == FILE.read_bytes()


def test_a_line_that_is_refused_can_be_continued(window, server):
    assert window.settings.add_extension(EDGE)
    window.maps.background.add("Skille", f"crs=EPSG:25833&format=image/png&layers=kant&styles=&url={server}/wms")
    form = extension(window, "følg-kant")
    draw(window, (6600000, 100100), (6600050, 100106))
    right_click(window)
    assert "Ikke utført" in shown_in(form) and not window.workspace.session.can_undo
    draw(window, (6600100, 100100))
    right_click(window)
    assert window.workspace.session.can_undo


def test_edges_are_read_from_norge_i_bilder(window, aerial, monkeypatch):
    assert window.settings.add_extension(EDGE)
    fill_in(monkeypatch, (USER, PASSWORD), remember=False)
    nib_item(aerial).setCheckState(Qt.CheckState.Checked)
    result = window.workspace.session.run("mål-kanter", {})
    assert result.messages[0].endswith("færre på 0")


def test_the_quick_classes_can_be_edited(window, monkeypatch):
    from ardig.gui.editing.quick_classes import QuickClassDialog

    opened = []
    monkeypatch.setattr(QuickClassDialog, "exec", lambda dialog: opened.append(dialog.parent()))
    window.editing.edit_classes.trigger()
    assert opened == [window]


def test_the_theme_is_changed_without_replacing_the_style(window):
    """Qt kan krasje når stilen byttes ut mens vinduet er i bruk."""
    style = QgsApplication.style()
    window.settings.theme_action.trigger()
    window.settings.theme_action.trigger()
    assert QgsApplication.style() == style


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("..NØ\n", "..NØ\n1 2 ...KP x\n"),
        ("..NØ\n", "..NØ\n1\n"),
        ("..REF", "..REF 1e9"),
        ("...ENHET 0.01", "...ENHET NaN"),
        ("...ENHET 0.01", "...ENHET 0"),
        ("..NØ\n", "..NØ\n999999999999999 1\n"),
    ],
)
def test_a_damaged_file_is_not_opened_and_the_open_one_stays(window, tmp_path, monkeypatch, old, new):
    text = FILE.read_text("utf-8")
    assert old in text
    bad = tmp_path / "skadet.sos"
    bad.write_text(text.replace(old, new), "utf-8")
    said = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: said.append(args[1]))
    before = areas(window)
    assert not window.open(bad)
    assert said == ["Filen kunne ikke åpnes"]
    assert areas(window) == before


def test_the_class_from_one_file_is_not_used_in_a_file_without_classes(window, tmp_path):
    from loose_data import document

    empty = tmp_path / "tom.sos"
    document().write(empty)
    window.editing.new_point.trigger()
    window.editing.class_actions[1].trigger()
    window.editing.new_point.trigger()
    assert window.open(empty)
    window.editing.new_point.trigger()  # ga AttributeError
    assert window.editing.new_class is None
    window.editing.edit_classes.trigger()
    assert "når en AR5-fil er åpen" in message(window)
