"""«Splitt grense» i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from test_gui import click, message, move_mouse  # noqa: E402

POINT = (6600030, 100102)


def test_a_click_splits_the_boundary_under_the_pointer(window):
    original = window.workspace.session.document
    window.editing.split_boundary.trigger()
    move_mouse(window, POINT)
    assert message(window).startswith("Klikk for å dele grensen her")
    click(window, *POINT)
    document = window.workspace.session.document
    assert len(document.by_serial) == len(original.by_serial) + 1
    assert window.editing.split_boundary.isChecked()
    window.editing.undo()
    assert window.workspace.session.document is original
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.editing.split_boundary.isChecked()
