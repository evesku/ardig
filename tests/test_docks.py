"""Panelene rundt kartet: minimere, flytte, skjule og huske. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE, delete_window  # noqa: E402
from qgis.core import QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QApplication, QLabel, QMenu  # noqa: E402

from ardig.gui.docks import BOTTOM, HEADER, LEFT, RIGHT, STATE, TOP  # noqa: E402
from ardig.gui.window import Window  # noqa: E402

BUTTON = Qt.MouseButton.LeftButton
LISTS = ["arbeidsliste", "skanning", "merknader", "sok", "topologi"]
START = {LEFT: [LISTS, ["kartlag"]], RIGHT: [["egenskaper"], ["hurtigklasser"]], TOP: [], BOTTOM: []}


def layout(window) -> dict:
    QTest.qWait(20)
    return {area: [[p.key for p in group] for group in window._panels.groups(area)] for area in START}


def in_front(widget) -> bool:
    """Om panelet synes. Qt sier at fanene bak også er synlige."""
    QTest.qWait(20)
    return not widget.visibleRegion().isEmpty()


def send(widget, kind, at: QPoint, held=BUTTON) -> None:
    """QTest flytter bare pekeren, og da når ikke draget fram uten en skjerm."""
    button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else BUTTON
    where = QPointF(at), QPointF(widget.mapToGlobal(at))
    QApplication.sendEvent(widget, QMouseEvent(kind, *where, button, held, Qt.KeyboardModifier.NoModifier))


def drag(window, key: str, to: QPoint, release: bool = True) -> None:
    header, kinds = window._panels.all[key].header, QEvent.Type
    to = header.mapFrom(window, to)
    send(header, kinds.MouseButtonPress, QPoint(100, 10))
    for place in (QPoint(130, 25), to):
        send(header, kinds.MouseMove, place)
    if release:
        send(header, kinds.MouseButtonRelease, to, Qt.MouseButton.NoButton)
    QTest.qWait(20)


def on(window, key: str, share: float) -> QPoint:
    """Et sted på panelet, så langt ned som ``share`` sier."""
    rect = window._panels.all[key].geometry()
    return QPoint(rect.center().x(), rect.y() + int(rect.height() * share))


@pytest.mark.parametrize("larger", [0, 1.5])
def test_the_standard_layout_fits_without_scrolling(window, larger):
    window.resize(1280, 820)
    font = window._quick.font()
    font.setPointSizeF(font.pointSizeF() + larger)
    window._quick.setFont(font)
    QTest.qWait(20)
    window._panels.reset()
    assert layout(window) == START
    for key in ("hurtigklasser", "kartlag"):
        body = window._panels.all[key]._body
        assert body.verticalScrollBar().maximum() == 0, key


@pytest.mark.parametrize("key", ["hurtigklasser", "egenskaper", "kartlag", "skanning"])
def test_every_panel_can_be_minimised(window, key):
    panel = window._panels.all[key]
    window._panels.show(panel)
    QTest.qWait(20)
    before = panel.height()
    QTest.mouseClick(panel.header, BUTTON, pos=QPoint(100, 10))
    QTest.qWait(20)
    assert panel.height() == HEADER and not panel.content.isVisible() and panel.header.isVisible()
    QTest.mouseClick(panel.header.fold, BUTTON)
    QTest.qWait(20)
    assert panel.content.isVisible() and abs(panel.height() - before) <= 2


def test_a_minimised_panel_opens_when_it_is_needed(window):
    panel = window._panels.of(window.workflow.search)
    panel.toggle()
    window.workflow.search_action.trigger()
    assert not panel.minimised and in_front(window.workflow.search)
    panel.hide()
    window.workflow.search_action.trigger()
    assert in_front(window.workflow.search)


@pytest.mark.parametrize(
    "key, target, share, expected",
    [
        ("hurtigklasser", "egenskaper", 0.1, {RIGHT: [["hurtigklasser"], ["egenskaper"]]}),
        ("hurtigklasser", "egenskaper", 0.5, {RIGHT: [["egenskaper", "hurtigklasser"]]}),
        ("kartlag", "egenskaper", 0.9, {LEFT: [LISTS], RIGHT: [["egenskaper"], ["kartlag"], ["hurtigklasser"]]}),
        ("arbeidsliste", "kartlag", 0.9, {LEFT: [LISTS[1:], ["kartlag"], ["arbeidsliste"]]}),
        ("arbeidsliste", "arbeidsliste", 0.95, {LEFT: [LISTS[1:], ["arbeidsliste"], ["kartlag"]]}),
        ("egenskaper", "egenskaper", 0.5, {}),
    ],
)
def test_panels_are_dragged_to_other_panels(window, key, target, share, expected):
    drag(window, key, on(window, target, share))
    assert layout(window) == START | expected
    panel = window._panels.all[key]
    assert panel.content.isVisible() and not window._panels._target.isVisible()


@pytest.mark.parametrize("area, x, y", [(BOTTOM, 0.5, 0.95), (TOP, 0.5, 0.05), (LEFT, 0.05, 0.5), (None, 0.5, 0.5)])
def test_panels_are_dragged_to_the_sides_of_the_map(window, area, x, y):
    middle = window.centralWidget().geometry()
    drag(window, "hurtigklasser", middle.topLeft() + QPoint(int(middle.width() * x), int(middle.height() * y)))
    groups = layout(window)
    if area is None:
        assert groups == START
    else:
        assert groups[area][-1] == ["hurtigklasser"] and groups[RIGHT] == [["egenskaper"]]


def test_escape_stops_the_move(window):
    header = window._panels.all["kartlag"].header
    drag(window, "kartlag", on(window, "egenskaper", 0.5), release=False)
    assert window._panels._target.isVisible() and window._panels._target.geometry() == window._panels.all["egenskaper"].geometry()
    QTest.keyClick(header, Qt.Key.Key_Escape)
    QTest.mouseRelease(header, BUTTON, pos=QPoint(5, 5))
    assert not window._panels._target.isVisible() and layout(window) == START


def test_the_menu_shows_and_hides_panels(window):
    panels, menu = window._panels, QMenu()
    panels.fill_menu(menu)
    actions = {action.text(): action for action in menu.actions()}
    assert all(actions[panel.name].isChecked() for panel in panels.all.values())
    actions["Hurtigklasser"].trigger()
    assert not window._quick.isVisible()
    actions["Hurtigklasser"].trigger()
    assert window._quick.isVisible()
    actions["Kartlag"].trigger()
    panels.move(panels.all["egenskaper"], BOTTOM)
    panels.all["sok"].toggle()
    actions["Standardoppsett"].trigger()
    assert layout(window) == START and not any(panel.minimised for panel in panels.all.values())


def test_a_panel_can_be_its_own_window_and_come_back(window):
    panels, quick = window._panels, window._panels.all["hurtigklasser"]
    panels.float(quick)
    assert quick.isFloating() and layout(window)[RIGHT] == [["egenskaper"]]
    panels.move(quick, RIGHT)
    assert not quick.isFloating() and layout(window) == START


def test_all_panels_are_hidden_and_come_back(window):
    panels = window._panels
    panels.show(panels.all["merknader"])
    panels.all["kartlag"].hide()
    before, width = layout(window), window.canvas.width()
    window._toggle_panels.trigger()
    assert not any(panel.shown for panel in panels.all.values())
    QTest.qWait(20)
    assert window.canvas.width() > width
    window._toggle_panels.trigger()
    assert layout(window) == before and in_front(window._remarks_list) and not panels.all["kartlag"].shown


def test_the_layout_is_remembered(window):
    panels = window._panels
    panels.move(panels.all["kartlag"], RIGHT)
    panels.move(panels.all["skanning"], BOTTOM)
    panels.all["hurtigklasser"].toggle()
    panels.all["merknader"].hide()
    before = layout(window)
    window.close()
    again = Window()
    again.resize(1328, 700)
    again.show()
    QTest.qWait(50)
    try:
        assert layout(again) == before
        quick = again._panels.all["hurtigklasser"]
        assert quick.minimised and quick.height() == HEADER and not again._panels.all["merknader"].shown
        assert again.open(FILE) and layout(again) == before
        quick.toggle()
        QTest.qWait(20)
        assert again._quick.isVisible() and quick.height() > HEADER
    finally:
        delete_window(again)


def test_a_new_panel_is_shown_with_an_old_layout(window):
    """Den som har lagret et oppsett, skal også få se panelene som kommer i nye versjoner."""
    panels = window._panels
    panels.all["kartlag"].hide()
    panels.save()
    new = panels.add("nytt", "Nytt", QLabel("Her"), beside="arbeidsliste")
    panels.start()
    assert layout(window)[LEFT] == [[*LISTS, "nytt"]] and new.shown and not panels.all["kartlag"].shown


def test_a_layout_that_cannot_be_read_gives_the_standard(window):
    QgsSettings().setValue(STATE, b"tull")
    window._panels.start()
    assert layout(window) == START


def test_registration_belongs_to_the_properties(window):
    properties = window._panels.all["egenskaper"]
    assert properties.isAncestorOf(window._surface) and properties.isAncestorOf(window._registration)


def test_layout_saved_before_the_view_bar_keeps_both_bars(window):
    """Oppsettet på maskinen til brukeren kan være lagret før linjen for visning fantes."""
    bar, view = window._bar, window._view_bar
    window.removeToolBar(view)
    window._panels.save()
    other = Window()
    other.resize(1328, 700)
    other.show()
    QTest.qWait(20)
    try:
        assert other._bar.isVisible() and other._view_bar.isVisible()
        assert other._view_bar.y() >= other._bar.geometry().bottom()
        assert other._view_bar.width() == other._bar.width() == other.width()
    finally:
        delete_window(other)
