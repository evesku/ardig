"""«Fjern punkt» i kartvinduet, og delingen av verktøylinjen. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QLabel  # noqa: E402

from test_gui import click, message, move_mouse  # noqa: E402
from test_gui_loose import loose  # noqa: E402, F401

POINT = (6600030, 100102)


def test_a_click_removes_the_point_under_the_pointer(window):
    original = window.workspace.session.document
    window.editing.remove_point.trigger()
    move_mouse(window, POINT)
    assert message(window).startswith("Klikk for å fjerne punktet")
    click(window, *POINT)
    document = window.workspace.session.document
    assert len(document.by_serial[1].points) == 3 and window.editing.remove_point.isChecked()
    window.editing.undo()
    assert window.workspace.session.document is original
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not window.editing.remove_point.isChecked()


def headings(window) -> list[str]:
    window.module_tools.toggle("Redigering")
    QgsApplication.processEvents()
    row = window.module_tools.rows["Redigering"]
    return [label.text() for label in row.findChildren(QLabel, "rowgroup") if label.isVisible()]


def test_the_row_is_divided_by_what_the_file_needs(window):
    assert headings(window) == ["Alle filer", "Krever flater"]


def test_a_file_without_surfaces_has_its_own_part(loose):  # noqa: F811
    assert headings(loose) == ["Alle filer", "Uten flater"]
