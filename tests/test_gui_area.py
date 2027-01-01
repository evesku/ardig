"""Velge med boks og polygon i kartet."""

from __future__ import annotations

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import QEvent, Qt  # noqa: E402
from qgis.PyQt.QtGui import QKeyEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from test_gui import LEFT, click, message, only_areas, pixel, pull, view_center  # noqa: E402, F401

SHIFT = Qt.KeyboardModifier.ShiftModifier


def chosen(window) -> set[int]:
    groups = window.workspace.session.document.groups
    return {groups[index].serial for index in window.workspace.chosen}


def box(window, start, stop) -> None:
    pull(window, start, stop, LEFT, SHIFT)


def corners(window, *places) -> None:
    for place in places:
        QTest.mouseClick(window.canvas.viewport(), LEFT, SHIFT, pixel(window, *place))


def release_shift(window) -> None:
    event = QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier)
    QgsApplication.sendEvent(window.canvas, event)


def test_a_box_adds_everything_it_overlaps(window, only_areas):
    assert window.open(only_areas)
    before = view_center(window)
    box(window, (6600040, 100020), (6600060, 100040))
    assert chosen(window) == {5} and view_center(window) == before
    box(window, (6600010, 100170), (6600030, 100190))
    assert chosen(window) == {5, 6}
    assert message(window) == "Valgt: 2 flater og punkt"


def test_a_polygon_is_finished_when_shift_is_released(window, only_areas):
    assert window.open(only_areas)
    corners(window, (6600040, 100020), (6600060, 100020), (6600060, 100040))
    assert not chosen(window)
    release_shift(window)
    assert chosen(window) == {5}


def test_two_corners_choose_nothing(window, only_areas):
    assert window.open(only_areas)
    corners(window, (6600040, 100020), (6600060, 100040))
    release_shift(window)
    assert not chosen(window) and "tre hjørner" in message(window)


def test_escape_drops_the_polygon_and_keeps_the_selection(window, only_areas):
    assert window.open(only_areas)
    click(window, 6600050, 100030)
    corners(window, (6600010, 100170), (6600030, 100170), (6600030, 100190))
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape, SHIFT)
    release_shift(window)
    assert chosen(window) == {5}


def test_a_box_takes_boundaries_too(window, only_areas):
    assert window.open(only_areas)
    box(window, (6600040, 100090), (6600060, 100110))
    assert chosen(window) == {5, 6} and window.workspace.curves
    assert message(window).startswith("Valgt: 2 flater og punkt og ")


def test_only_boundaries_are_chosen_when_only_boundaries_are_shown(window, only_areas):
    assert window.open(only_areas)
    window.view.plain.trigger()
    box(window, (6599990, 99990), (6600110, 100210))
    curves = window.workspace.curves
    assert len(curves) > 1 and not window.workspace.chosen
    assert [group.serial for group in window.editing._in_menu] == curves
    # Ctrl+klikk tar bort og legger til én grense.
    click(window, 6600000, 100050, Qt.KeyboardModifier.ControlModifier)
    assert len(window.workspace.curves) == len(curves) - 1
    click(window, 6600000, 100050, Qt.KeyboardModifier.ControlModifier)
    assert sorted(window.workspace.curves) == sorted(curves)


def test_backspace_removes_the_last_corner(window, only_areas):
    assert window.open(only_areas)
    corners(window, (6600040, 100020), (6600060, 100020), (6600060, 100040))
    QgsApplication.sendEvent(window.canvas, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, SHIFT))
    release_shift(window)
    assert not chosen(window) and "tre hjørner" in message(window)
