"""Egenskaper kopiert fra en annen gruppe i kartvinduet."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import click, message, move_mouse, only_areas  # noqa: E402, F401
from test_gui_details import FIELD, FOREST, LINE, opened, pick, values, write  # noqa: E402, F401
from test_gui_loose import loose  # noqa: E402, F401

from ardig.gui.editing.copy_tool import CopyDialog  # noqa: E402

SHIFT = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def answers(monkeypatch):
    """Dialogene som ble vist, som (teksten i hver rad, det som var krysset av). Settes ``change``, brukes den først."""

    class Answers(list):
        change = None
        accept = True

    found = Answers()

    def show(dialog):
        items = [dialog.list.topLevelItem(row) for row in range(dialog.list.topLevelItemCount())]
        if found.change:
            found.change({item.text(0): item for item in items})
        found.append(({item.text(0): (item.text(1), item.text(2)) for item in items}, dialog.choices))
        return found.accept

    monkeypatch.setattr(CopyDialog, "exec", show)
    return found


def fill(window):
    """Gi flaten verdier å kopiere."""
    click(window, *FIELD)
    pick(window, "OPPHAV", "NIBIO")
    write(window, "DATAFANGSTDATO", "1.6.2020")


def test_boundary_gets_properties_from_a_surface(opened, answers):  # noqa: F811
    fill(opened)
    click(opened, *LINE)
    QTest.keyClick(opened.canvas, Qt.Key.Key_C, SHIFT)
    assert opened.editing.copy.isChecked() and "Klikk på flaten, grensen eller punktet .KURVE 3" in message(opened)
    move_mouse(opened, FIELD)
    assert message(opened) == "Klikk for å kopiere fra .FLATE 5"
    click(opened, *FIELD)
    [(rows, chosen)] = answers
    assert rows["OPPHAV"] == ("nibio (NIBIO)", "Mangler") and rows["ARTYPE"][1].startswith("Kan ikke kopieres: finnes ikke")
    assert chosen["OPPHAV"] and chosen["DATAFANGSTDATO"] and "ARTYPE" not in chosen
    assert values(opened, 3, "OPPHAV") == ["nibio"] and values(opened, 3, "DATAFANGSTDATO") == ["20200601"]
    assert "til .KURVE 3" in message(opened) and opened.workspace.curve == 3
    assert not opened.editing.copy.isChecked() and opened.canvas.mapTool() is opened.editing.move_tool
    opened.editing.undo()
    assert values(opened, 3, "OPPHAV") == [] == values(opened, 3, "DATAFANGSTDATO")


def test_the_choices_are_remembered_and_can_be_repeated(opened, answers):  # noqa: F811
    QTest.keyClick(opened.canvas, Qt.Key.Key_V, SHIFT)
    assert message(opened).startswith("Ingenting er kopiert ennå")
    fill(opened)
    answers.change = lambda items: items["DATAFANGSTDATO"].setCheckState(0, Qt.CheckState.Unchecked)
    click(opened, *LINE)
    opened.editing.copy.trigger()
    click(opened, *FIELD)
    assert values(opened, 3, "OPPHAV") == ["nibio"] and values(opened, 3, "DATAFANGSTDATO") == []
    answers.change = None
    click(opened, *FOREST)
    QTest.keyClick(opened.canvas, Qt.Key.Key_V, SHIFT)
    assert values(opened, 6, "OPPHAV") == ["nibio"] and values(opened, 6, "ARTYPE") == ["30"] and len(answers) == 1
    opened.editing.copy.trigger()
    click(opened, *FIELD)
    assert not answers[1][1]["DATAFANGSTDATO"] and answers[1][1]["ARTYPE"]
    assert values(opened, 6, "ARTYPE") == values(opened, 5, "ARTYPE")


def test_nothing_is_copied_when_the_user_changes_their_mind(opened, answers):  # noqa: F811
    opened.workspace.point_at(None)
    opened.editing.copy.trigger()
    assert message(opened).startswith("Velg først") and not opened.editing.copy.isChecked()
    click(opened, *FIELD)
    opened.editing.copy.trigger()
    click(opened, *FIELD)
    assert message(opened) == "Klikk på en annen gruppe enn den som er valgt" and not answers
    answers.accept = False
    click(opened, *FOREST)
    assert len(answers) == 1 and opened.editing.copy.isChecked()
    QTest.keyClick(opened.canvas, Qt.Key.Key_Escape)
    assert not opened.editing.copy.isChecked() and not opened.workspace.session.can_undo
    assert opened.workspace.selected is not None


def test_point_is_a_source_too(loose, answers):  # noqa: F811
    click(loose, 6600050, 100050)
    pick(loose, "OPPHAV", "NIBIO")
    click(loose, 6600080, 100100)
    assert loose.workspace.curve == 2
    loose.editing.copy.trigger()
    move_mouse(loose, (6600050, 100050))
    assert message(loose) == "Klikk for å kopiere fra .PUNKT 3"
    click(loose, 6600050, 100050)
    assert values(loose, 2, "OPPHAV") == ["nibio"] and values(loose, 2, "ARAVGRTYPE") == ["3000"]


def test_the_dialog_can_only_copy_when_something_is_chosen(opened):  # noqa: F811
    from ardig.copying import Copyable

    rows = [Copyable("OPPHAV", "nibio", ("",), "", True), Copyable("ARTYPE", "21", ("",), "finnes ikke", False)]
    dialog = CopyDialog(".FLATE 5", ".KURVE 3", rows, {}, opened)
    assert dialog.choices == {"OPPHAV": True} and dialog.copy_button.isEnabled()
    dialog.list.topLevelItem(0).setCheckState(0, Qt.CheckState.Unchecked)
    assert not dialog.copy_button.isEnabled()
