"""Fritekst på flatene i kartvinduet."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QMessageBox  # noqa: E402
from test_gui import click, message, move_mouse, only_areas, shown  # noqa: E402, F401
from test_gui_loose import loose  # noqa: E402, F401

from ardig.gui.window import Window  # noqa: E402
from ardig.properties import free_text  # noqa: E402

FIELD, FOREST = (6600050, 100030), (6600020, 100180)


def text(window, serial) -> str:
    return free_text(window.workspace.session.document.by_serial[serial], "STRENG")


@pytest.fixture
def opened(window, only_areas):  # noqa: F811
    assert window.open(only_areas)
    window.activateWindow()
    QTest.qWait(20)
    return window


def write(window, words, end=Qt.Key.Key_Return):
    QTest.keyClick(window.canvas, Qt.Key.Key_K)
    field = window.editing.surface.text
    assert field.hasFocus()
    QTest.keyClicks(field, words)
    if end:
        QTest.keyClick(field, end)


def test_text_is_written_with_the_keyboard_and_initials(opened):
    QTest.keyClicks(opened.editing.registration.initials, "e1ves")
    assert opened.editing.registration.initials.text() == "EVE"
    move_mouse(opened, FIELD)
    write(opened, "sjekk 123 åker")
    assert text(opened, 5) == "EVE sjekk 123 åker" and opened.canvas.hasFocus()
    assert message(opened) == "Streng på flate 5: EVE sjekk 123 åker"
    assert opened.workspace.session.document.by_serial[5].values("ARTYPE") == ["21"]
    write(opened, " til")
    assert text(opened, 5) == "EVE sjekk 123 åker til"
    opened.editing.undo()
    assert text(opened, 5) == "EVE sjekk 123 åker" == opened.editing.surface.text.text()
    opened.editing.surface.text.selectAll()
    write(opened, "", None)
    opened.editing.surface.text.selectAll()
    QTest.keyClick(opened.editing.surface.text, Qt.Key.Key_Backspace)
    QTest.keyClick(opened.editing.surface.text, Qt.Key.Key_Return)
    assert text(opened, 5) == "" and message(opened) == "Streng på flate 5 er fjernet"
    other = Window()
    assert other.editing.registration.initials.text() == "EVE"
    other.dispose()


def test_escape_drops_the_text(opened):
    click(opened, *FIELD)
    write(opened, "feil", Qt.Key.Key_Escape)
    assert opened.editing.surface.text.text() == "" and not opened.workspace.session.can_undo and opened.canvas.hasFocus()
    assert opened.workspace.chosen


def test_unfinished_text_is_kept_when_the_user_goes_on(opened, tmp_path):
    click(opened, *FIELD)
    write(opened, "første", None)
    move_mouse(opened, FOREST)
    assert opened.editing.surface.text.text() == "første"
    click(opened, *FOREST)
    assert text(opened, 5) == "første" and text(opened, 6) == "" and opened.editing.surface.text.text() == ""
    write(opened, "andre", None)
    opened.control.next_remark.trigger()
    assert text(opened, 6) == "andre"
    write(opened, "tredje", None)
    opened.editing.undo()
    assert text(opened, 7) == "" and text(opened, 6) == "andre"


def test_several_surfaces_get_the_same_text(opened):
    click(opened, *FIELD)
    write(opened, "en")
    click(opened, *FOREST, Qt.KeyboardModifier.ControlModifier)
    field = opened.editing.surface.text
    assert field.text() == "" and field.placeholderText() == "Flere verdier"
    QTest.keyClick(opened.canvas, Qt.Key.Key_K)
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert text(opened, 5) == "en" and text(opened, 6) == ""
    write(opened, "begge")
    assert text(opened, 5) == text(opened, 6) == "begge" and message(opened) == "Streng på 2 flater: begge"
    opened.editing.undo()
    assert text(opened, 5) == "en" and text(opened, 6) == ""


def test_text_is_shown_under_the_pointer_and_found(opened):
    click(opened, *FIELD)
    write(opened, "sjekk grensen")
    renderer = opened.workspace.layers.controls.marks.renderer()
    assert [category.value() for category in renderer.categories()] == ["tekst"]
    opened.workspace.select(None)
    move_mouse(opened, FIELD)
    assert "sjekk grensen" in shown(opened)
    opened.workflow.search.field.setText("streng = *")
    opened.workflow.search.search()
    opened.workflow.select_hits.trigger()
    assert [opened.workspace.session.document.groups[i].serial for i in opened.workspace.chosen] == [5]


def test_text_on_a_point_without_a_surface(loose):  # noqa: F811
    loose.activateWindow()
    move_mouse(loose, (6600050, 100050))
    write(loose, "sjekk")
    assert text(loose, 3) == "sjekk" and message(loose) == "Streng på punkt 3: sjekk"
    assert next(loose.workspace.layers.points.getFeatures())["streng"] == "<div>sjekk</div>"


def test_closing_the_file_asks_about_unfinished_text(opened, monkeypatch):
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: asked.append(True) or QMessageBox.StandardButton.Cancel)
    click(opened, *FIELD)
    write(opened, "nesten ferdig", None)
    assert not opened.close_file()
    assert asked == [True] and text(opened, 5) == "nesten ferdig"
