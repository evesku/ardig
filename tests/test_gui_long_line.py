"""Linjen følger pekeren, også når kontrollen av den tar tid."""

import time

import pytest

pytest.importorskip("qgis.gui")


class Move:
    """Det verktøyet trenger å vite om en musebevegelse."""

    def __init__(self, place):
        self._place = place

    def mapPoint(self):
        return self._place


@pytest.fixture
def tool(window):
    from qgis.core import QgsPointXY

    window.editing.island.trigger()
    tool = window.canvas.mapTool()
    tool._points = [QgsPointXY(100110, 6600010), QgsPointXY(100140, 6600010)]
    return tool


def test_a_slow_check_waits_until_the_pointer_rests(tool, application, monkeypatch):
    from ardig.gui.editing import line_tool
    from qgis.core import QgsPointXY

    monkeypatch.setattr(line_tool, "SLOW", 0.0)
    checked, sketch = [], tool.sketch
    monkeypatch.setattr(tool, "sketch", lambda line: checked.append(line[-1]) or sketch(line))
    tool._preview(tool.path())
    checked.clear()
    places = [QgsPointXY(100120 + i, 6600030) for i in range(5)]
    for place in places:
        tool.canvasMoveEvent(Move(place))
        assert tool._band.getPoint(0, 2) == place  # linjen følger pekeren med en gang
    assert not checked
    end = time.monotonic() + 5
    while not checked and time.monotonic() < end:
        application.processEvents()
        time.sleep(0.01)
    assert checked == [places[-1]]
    assert tool.valid


def test_nothing_is_checked_after_the_line_is_dropped(tool, application, monkeypatch):
    from ardig.gui.editing import line_tool
    from qgis.core import QgsPointXY

    monkeypatch.setattr(line_tool, "SLOW", 0.0)
    tool._preview(tool.path())
    tool.canvasMoveEvent(Move(QgsPointXY(100120, 6600030)))
    assert tool._resting.isActive()
    tool.cancel()
    assert not tool._resting.isActive()
