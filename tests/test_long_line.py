"""Å tegne en lang linje skal gå like fort som å tegne en kort."""

import math
import random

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
