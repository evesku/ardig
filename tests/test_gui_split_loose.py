"""Alt+klikk med «Splitt grense» i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from loose_data import FRAME, curve, document  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from test_gui import click, drag, message  # noqa: E402

ALT = Qt.KeyboardModifier.AltModifier


@pytest.fixture
def line(window, tmp_path):
    path = tmp_path / "linje.sos"
    document(FRAME, curve(2, (5000, 2000), (5000, 8000), (5000, 12000), (5000, 18000))).write(path)
    assert window.open(path)
    window.canvas.refresh()
    return window


def ends(window) -> list[tuple[tuple[int, int], ...]]:
    groups = window.workspace.session.document.by_serial
    return [groups[serial].coordinates for serial in sorted(groups) if serial != 1]


def test_an_end_split_off_with_alt_is_moved_and_removed_alone(line):
    window = line
    place = window.workspace.finder.world((5000, 12000))
    along = window.workspace.finder.world((5000, 11000))
    window.editing.split_boundary.trigger()
    click(window, *place, ALT)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    first, second = ends(window)
    assert first[-1] == second[0] == (5000, 12000), message(window)

    click(window, *along)
    drag(window, place, window.workspace.finder.world((7000, 12000)))
    first, second = ends(window)
    assert first[-1] != second[0] and second[0] == (5000, 12000), message(window)

    window.editing.remove_point.trigger()
    click(window, *window.workspace.finder.world(first[-1]))
    assert ends(window)[0] == first[:-1] and ends(window)[1] == second, message(window)
