"""Kartet, flybildene og 3D bytter plass. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from conftest import delete_window  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication  # noqa: E402

from ardig.gui.window import Window  # noqa: E402

BUTTON = Qt.MouseButton.LeftButton


@pytest.fixture
def views(window, monkeypatch):
    """Visningene med flybildene og 3D framme, uten å hente noe fra nettet."""
    module = window.visualisation
    for panel in (module.compare, module.relief):
        monkeypatch.setattr(panel, "turn", lambda on, panel=panel: panel.setVisible(on) or on)
    module.compare_action.trigger()
    module.relief_action.trigger()
    QTest.qWait(20)
    return module.maps


def place(window, views, key: str) -> tuple[int, int, int, int]:
    box = views.box(key)
    at = box.mapTo(window, QPoint(0, 0))
    return at.x(), at.y(), box.width(), box.height()


def places(window, views) -> dict:
    QTest.qWait(20)
    return {key: place(window, views, key) for key in ("compare", "relief", "map")}


def drag(window, views, key: str, to: str) -> None:
    header, kinds = views.box(key).header, QEvent.Type
    target = views.box(to)
    end = header.mapFrom(window, target.mapTo(window, target.rect().center()))
    for kind, at in (
        (kinds.MouseButtonPress, QPoint(60, 10)),
        (kinds.MouseMove, QPoint(90, 30)),
        (kinds.MouseMove, end),
        (kinds.MouseButtonRelease, end),
    ):
        button = Qt.MouseButton.NoButton if kind == kinds.MouseMove else BUTTON
        held = Qt.MouseButton.NoButton if kind == kinds.MouseButtonRelease else BUTTON
        where = QPointF(at), QPointF(header.mapToGlobal(at))
        QApplication.sendEvent(header, QMouseEvent(kind, *where, button, held, Qt.KeyboardModifier.NoModifier))
    QTest.qWait(20)


def same(first: dict, second: dict) -> bool:
    return all(abs(a - b) <= 2 for key in first for a, b in zip(first[key], second[key]))


def test_the_map_alone_has_no_header(window):
    views = window.visualisation.maps
    assert not views.box("map").header.isVisible() and not views.column.isVisible()


@pytest.mark.parametrize("first, second", [("map", "compare"), ("map", "relief"), ("relief", "compare")])
def test_dragging_a_view_onto_another_swaps_them_and_keeps_the_places(window, views, first, second):
    before = places(window, views)
    drag(window, views, first, second)
    assert same(places(window, views), before | {first: before[second], second: before[first]})
    assert window.canvas.isVisible() and not views._target.isVisible()


def test_the_menu_swaps_views_and_the_standard_layout_puts_them_back(window, views):
    before = places(window, views)
    actions = {action.text(): action for action in views.move_menu(views.box("map")).actions()}
    actions["Bytt plass med 3D"].trigger()
    assert same(places(window, views), before | {"map": before["relief"], "relief": before["map"]})
    window.settings.panels.standard()
    assert same(places(window, views), before)


def test_two_views_are_side_by_side_wherever_they_are(window, views):
    views.swap("map", "relief")
    window.visualisation.relief_action.trigger()
    now = places(window, views)
    assert now["compare"][1] == now["map"][1] and now["compare"][0] < now["map"][0]
    assert abs(now["compare"][2] - now["map"][2]) < 20


def test_the_cross_closes_the_view(window, views):
    views.box("compare").header.close_button.click()
    QTest.qWait(20)
    assert not window.visualisation.compare.isVisible() and not window.visualisation.compare_action.isChecked()
    assert not views.box("map").header.close_button.isVisible()


def test_the_places_are_remembered(window, views):
    views.swap("map", "compare")
    window.close()
    again = Window()
    try:
        assert again.visualisation.maps.order == ["map", "relief", "compare"]
    finally:
        delete_window(again)
