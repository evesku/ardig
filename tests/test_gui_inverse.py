"""Parene av funksjoner i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from test_gui import click, message  # noqa: E402
from test_gui_split_loose import ends, line  # noqa: E402, F401


def test_each_click_is_undone_by_the_inverse(line):  # noqa: F811
    window, editing = line, line.editing
    original = ends(window)
    node = window.workspace.finder.world((5000, 12000))
    between = window.workspace.finder.world((5000, 10000))

    editing.add_point.trigger()
    click(window, *between)
    assert len(ends(window)[0]) == 5, message(window)
    editing.remove_point.trigger()
    assert not editing.add_point.isChecked()
    click(window, *between)
    assert ends(window) == original, message(window)

    editing.split_boundary.trigger()
    click(window, *node)
    assert len(ends(window)) == 2, message(window)
    editing.loosen.trigger()
    click(window, *node)
    assert window.workspace.session.document.by_serial[2].points[-1].kp == 999, message(window)
    editing.join_boundaries.trigger()
    click(window, *node)
    assert ends(window) == original, message(window)
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not editing.join_boundaries.isChecked()


def test_delete_line_leaves_points_alone_and_the_key_still_deletes(line):  # noqa: F811
    window, editing = line, line.editing
    click(window, *window.workspace.finder.world((5000, 10000)))
    editing.delete_point.trigger()
    assert message(window) == "Velg punktet du vil slette først" and len(ends(window)) == 1
    window.activateWindow()
    QTest.keyClick(window.canvas, Qt.Key.Key_Delete)
    QgsApplication.processEvents()
    assert not ends(window), message(window)


def test_the_pairs_stand_together_with_a_line_between(line):  # noqa: F811
    window, editing = line, line.editing
    window.module_tools.toggle("Redigering")
    QgsApplication.processEvents()
    row = window.module_tools.rows["Redigering"]
    order = [button.defaultAction() for button in row.buttons]
    for first, second in (
        (editing.split_boundary, editing.join_boundaries),
        (editing.add_point, editing.remove_point),
        (editing.boundary, editing.delete_line),
        (editing.new_point, editing.delete_point),
    ):
        assert order.index(second) == order.index(first) + 1
    assert editing.delete not in order
