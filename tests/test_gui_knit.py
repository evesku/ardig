"""Det samme som i test_knit, dratt med musen i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from test_gui import move_point  # noqa: E402
from test_knit import TARGET, content, ends_at_target  # noqa: E402


@pytest.fixture
def near_window(window, tmp_path):
    path = tmp_path / "nabo.sos"
    path.write_bytes(content())
    assert window.open(path)
    return window


def test_drag_near_a_point_snaps_and_knits(near_window):
    window = near_window
    original = window.workspace.session.document
    move_point(window, (6600060, 100099), (6600060, 100095), (6600060.6, 100090.6))
    document = window.workspace.session.document
    assert len(ends_at_target(document)) == 4
    window.editing.undo()
    assert window.workspace.session.document is original


def test_drag_outside_reach_does_not_snap(near_window):
    move_point(near_window, (6600060, 100099), (6600060, 100095), (6600070, 100080))
    document = near_window.workspace.session.document
    assert TARGET not in document.by_serial[1].coordinates
