"""Forlenge en grense fra en løs ende med «Tegn om»."""

import loose_data
import pytest
from loose_data import curve

from ardig.redraw import redraw_boundary
from ardig.sosi import SosiError


def document():
    return loose_data.document(
        curve(1, (1000, 1000), (1000, 2000), (1000, 3000)),
        curve(2, (500, 6000), (1500, 6000)),
    )


@pytest.mark.parametrize("at_end", [True, False])
def test_the_same_curve_grows(at_end):
    old = document()
    start, line = ((1000, 3000), [(1200, 4000), (1100, 5000)]) if at_end else ((1000, 1000), [(1200, 800), (1100, 500)])
    result = redraw_boundary(old, [start, *line])
    points = [(1000, 1000), (1000, 2000), (1000, 3000)]
    expected = [*points, *line] if at_end else [*line[::-1], *points]
    assert result.extended and result.curves == (1,)
    assert list(result.document.by_serial[1].coordinates) == expected
    assert set(result.document.by_serial) == set(old.by_serial)


def test_stops_at_the_next_boundary_with_a_node():
    result = redraw_boundary(document(), [(1000, 3000), (1000, 7000)]).document
    assert result.by_serial[1].coordinates[-1] == (1000, 6000)
    assert result.by_serial[1].points[-1].kp == 1
    parts = [g for g in result.by_serial.values() if g.serial != 1]
    assert len(parts) == 2 and all((1000, 6000) in g.coordinates for g in parts)


def test_connects_to_the_end_of_another_boundary():
    result = redraw_boundary(document(), [(1000, 3000), (500, 6000)]).document
    assert result.by_serial[1].coordinates[-1] == (500, 6000)
    assert result.by_serial[2].points[0].kp == 1 and len(result.by_serial) == 2


def test_from_the_middle_is_still_a_redraw():
    with pytest.raises(SosiError, match="to steder"):
        redraw_boundary(document(), [(1000, 2000), (3000, 2000)])


def test_kp_follows_the_end():
    old = loose_data.document(".KURVE 1:\n..OBJTYPE ArealressursGrense\n..NØ\n1000 1000\n..NØ\n1000 3000 ...KP 999\n")
    new = redraw_boundary(old, [(1000, 3000), (1000, 5000)]).document.by_serial[1]
    assert [p.kp for p in new.points] == [None, None, 999]


def test_cannot_run_through_a_formed_surface():
    old = loose_data.document(
        loose_data.FRAME,
        ".FLATE 2:\n..OBJTYPE ArealressursFlate\n..ARTYPE 21\n..REF :1\n..NØ\n5000 5000\n",
        curve(3, (5000, 30000), (5000, 25000)),
    )
    inside = redraw_boundary(old, [(5000, 25000), (5000, 10000)]).document
    assert inside.by_serial[3].coordinates[-1] == (5000, 20000)
