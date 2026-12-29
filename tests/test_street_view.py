"""Street View fra kartet. Hoppes over uten QGIS."""

from urllib.parse import parse_qs

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from qgis.PyQt.QtGui import QMouseEvent  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from ardig.gui.visualisation import street_view  # noqa: E402

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
NONE = Qt.KeyboardModifier.NoModifier


@pytest.fixture
def opened(monkeypatch) -> list[tuple[float, float]]:
    """Stedene nettleseren ble bedt om å åpne, som bredde og lengde."""
    places = []

    def open_url(url) -> bool:
        query = parse_qs(url.query())
        assert url.host() == "www.google.com" and query["map_action"] == ["pano"] and "key" not in query
        places.append(tuple(float(part) for part in query["viewpoint"][0].split(",")))
        return True

    monkeypatch.setattr(street_view.QDesktopServices, "openUrl", open_url)
    return places


def click(window, point, button=LEFT):
    QTest.mouseClick(window.canvas.viewport(), button, NONE, point)


def test_the_key_opens_the_place_under_the_pointer(window, opened):
    middle = window.canvas.viewport().rect().center()
    move = QEvent.Type.MouseMove
    event = QMouseEvent(move, QPointF(middle), QPointF(middle), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, NONE)
    QgsApplication.sendEvent(window.canvas.viewport(), event)
    assert window.workspace.pointer is not None
    window.visualisation.street_action.trigger()
    [(lat, lon)] = opened
    assert 57 < lat < 72 and 4 < lon < 32  # Norge, så koordinatene er regnet om
    assert not window.visualisation.street_action.isChecked()


def test_the_button_waits_for_a_click_and_leaves_the_tool_alone(window, application, opened):
    window.editing.split.trigger()
    tool = window.canvas.mapTool()
    window.workspace.pointer = None
    window.visualisation.street_action.trigger()
    assert window.visualisation.street_action.isChecked() and not opened
    click(window, QPoint(100, 100))
    assert len(opened) == 1 and not window.visualisation.street_action.isChecked()
    assert window.canvas.mapTool() is tool


@pytest.mark.parametrize("cancel", ["Esc", "høyreklikk", "knappen"])
def test_waiting_can_be_cancelled(window, opened, cancel):
    window.workspace.pointer = None
    window.visualisation.street_action.trigger()
    if cancel == "Esc":
        QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    elif cancel == "høyreklikk":
        click(window, QPoint(100, 100), RIGHT)
    else:
        window.workspace.pointer = None
        window.visualisation.street_action.trigger()
    assert not window.visualisation.street_action.isChecked()
    click(window, QPoint(100, 100))
    assert not opened


def test_nothing_to_show_without_a_file(window):
    assert window.visualisation.street_action.isEnabled()
    window.close_file()
    assert not window.visualisation.street_action.isEnabled()
