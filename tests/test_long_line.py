"""Å tegne en lang linje skal gå like fort som å tegne en kort."""

import math
import random
import time

import pytest
from loose_data import curve, document

from ardig.loose import add_boundary
from ardig.rules import NewBoundary
from ardig.split import _crosses_itself
from ardig.topology import _touch

PLAIN = NewBoundary({"OBJTYPE": "ArealressursGrense"}, (), {})


def test_crossings_are_found_wherever_they_are_on_the_line():
    """Samme svar som når alle linjestykkene prøves mot hverandre."""
    chance = random.Random(4)
    answers = set()
    for _ in range(400):
        line = [(chance.randrange(60), chance.randrange(60)) for _ in range(chance.randint(3, 6))]
        if len(set(line)) < len(line):
            continue
        segments = list(zip(line, line[1:]))
        apart = [(one, other) for i, one in enumerate(segments) for other in segments[i + 2 :]]
        crosses = any(_touch(*one, *other) for one, other in apart)
        if crosses:
            assert _crosses_itself(line)
        elif not any(_touch(a, b, c, c) or _touch(b, c, a, a) for (a, b), (_, c) in zip(segments, segments[1:])):
            assert not _crosses_itself(line)
        answers.add(crosses)
    assert answers == {True, False}


def test_a_long_boundary_through_many_others_is_cut_in_each():
    walls = [curve(i + 1, (0, 1000 * i + 500), (4000, 1000 * i + 500)) for i in range(60)]
    line = [(2000 + round(300 * math.sin(i / 5)), 200 * i) for i in range(300)]
    result = add_boundary(document(*walls), line, PLAIN, {})
    assert result.cut == tuple(range(1, 61))
    assert len(result.boundaries) == 61
    drawn = [result.document.by_serial[serial].coordinates for serial in result.boundaries]
    assert drawn[0][0] == line[0] and drawn[-1][-1] == line[-1]
    assert all(one[-1] == other[0] for one, other in zip(drawn, drawn[1:]))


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
