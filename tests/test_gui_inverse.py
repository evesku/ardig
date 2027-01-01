"""Parene av funksjoner i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from loose_data import FRAME, curve, document  # noqa: E402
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
        (editing.set_node, editing.remove_node),
        (window.topology.join, editing.loosen),
        (editing.boundary, editing.delete_line),
        (editing.new_point, editing.delete_point),
    ):
        assert order.index(second) == order.index(first) + 1
    assert editing.delete not in order


def test_a_node_is_set_at_a_crossing_and_removed_again(window, tmp_path):
    path = tmp_path / "kryss.sos"
    document(
        FRAME,
        curve(2, (5000, 2000), (5000, 18000)),
        curve(3, (2000, 10000), (8000, 10000)),
    ).write(path)
    assert window.open(path)
    window.canvas.refresh()
    editing = window.editing
    original = ends(window)
    crossing = window.workspace.finder.world((5000, 10000))

    dots = window.workspace.layers.nodes.layer
    assert dots.featureCount() == 1  # Rammen møter seg selv.
    editing.set_node.trigger()
    click(window, *crossing)
    assert dots.featureCount() == 2
    parts = ends(window)
    assert len(parts) == 4 and all((5000, 10000) in (p[0], p[-1]) for p in parts), message(window)
    editing.remove_node.trigger()
    assert not editing.set_node.isChecked()
    click(window, *crossing)
    assert sorted(ends(window)) == sorted(original), message(window)
    assert dots.featureCount() == 1
