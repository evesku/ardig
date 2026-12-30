"""Arbeidslisten i kartvinduet. Hoppes over uten QGIS."""

import json

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QMessageBox  # noqa: E402
from test_gui import draw, farm, message  # noqa: E402, F401

from ardig.gui.files import progress  # noqa: E402
from ardig.gui.workflow.search_panel import recent  # noqa: E402

KEYS, CTRL = Qt.Key, Qt.KeyboardModifier.ControlModifier


def at(window):
    return None if window.workspace.selected is None else window.workspace.session.document.groups[window.workspace.selected].serial


def press(window, key, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(window.canvas, key, modifier)


@pytest.fixture
def farmland(window, farm):  # noqa: F811
    """Gården, med jordbruksarealene som arbeidsliste."""
    assert window.open(farm)
    window.workflow.worklist_panel.suggestion.click()
    return window


def search(window, text):
    window.workflow.search_action.trigger()
    window.workflow.search.field.clear()
    QTest.keyClicks(window.workflow.search.field, text)


def test_the_list_is_empty_until_the_user_makes_one(window, farm):  # noqa: F811
    assert window.open(farm)
    panel = window.workflow.worklist_panel
    assert panel._hint.isVisible() and panel.suggestion.text() == "Jordbruksarealer" and not panel._list.isVisible()
    for key in (KEYS.Key_Space, KEYS.Key_Z):
        press(window, key)
        assert message(window).startswith("Ingen arbeidsliste ennå") and at(window) is None
    assert not window.workflow.approve.isChecked()
    assert not farm.with_name("gard.sos.ardig.json").exists()


def test_hits_become_the_list(window, farm):  # noqa: F811
    assert window.open(farm)
    search(window, "skog eller fulldyrka")
    window.workflow.search.search()
    window.workflow.search._main.click()
    panel = window.workflow.worklist_panel
    assert panel.isVisible() and panel._title.text() == "30 (Skog) eller 21 (Fulldyrka jord)"
    assert at(window) == 11 and panel.status.text() == "1 av 2" and recent() == ["skog eller fulldyrka"]
    press(window, KEYS.Key_Space)
    assert at(window) == 13


def test_control_enter_makes_the_list_while_typing(window, farm):  # noqa: F811
    assert window.open(farm)
    search(window, "fulldyrka")
    popup = window.workflow.search.field.suggestions.popup()
    assert popup.isVisible()
    QTest.keyClick(popup, KEYS.Key_Return, CTRL)
    assert at(window) == 11 and not popup.isVisible()
    search(window, "tullball")
    window.workflow.make_list.trigger()
    assert message(window).startswith("Ingen treff") and window.workflow.worklist.search == "fulldyrka"


def test_the_standard_search_is_one_click(window, farm):  # noqa: F811
    assert window.open(farm)
    window.workflow.search_action.trigger()
    standard = window.workflow.search.standard
    assert standard.isVisible()
    standard.click()
    assert [r.group.serial for r in window.workflow.search.hits.records] == [11, 12, 14] and not standard.isVisible()


def test_browsing_does_not_approve(farmland):
    window, status = farmland, farmland.workflow.worklist_panel.status
    assert at(window) == 11 and status.text() == "1 av 3"
    scale = window.canvas.scale()
    press(window, KEYS.Key_Space)
    assert at(window) == 12 and window.canvas.scale() == scale
    assert window.canvas.extent().center().x() == pytest.approx(100150, abs=1)
    press(window, KEYS.Key_Space)
    press(window, KEYS.Key_Space)
    assert at(window) == 11 and window.workflow.worklist.approved == set()
    press(window, KEYS.Key_Space, Qt.KeyboardModifier.ShiftModifier)
    assert at(window) == 14


def test_approving_stays_and_is_toggled(farmland):
    window, status = farmland, farmland.workflow.worklist_panel.status
    press(window, KEYS.Key_Z)
    assert at(window) == 11 and status.text() == "1 av 3, 1 godkjent" and window.workflow.approve.isChecked()
    press(window, KEYS.Key_Z)
    assert status.text() == "1 av 3" and not window.workflow.approve.isChecked()
    press(window, KEYS.Key_Z)
    press(window, KEYS.Key_Space)
    assert at(window) == 12 and not window.workflow.approve.isChecked()
    press(window, KEYS.Key_Z)
    press(window, KEYS.Key_Space)
    press(window, KEYS.Key_Z)
    press(window, KEYS.Key_Space)
    assert message(window) == "Arbeidslisten er gjennomgått, og alle er godkjent"
    window.workspace.select(next(i for i, g in enumerate(window.workspace.session.document.groups) if g.serial == 13))
    press(window, KEYS.Key_Z)
    assert "ikke med i arbeidslisten" in message(window) and window.workflow.worklist.approved == {11, 12, 14}
    assert window.workflow.approve.isChecked()


def test_drawing_continues_on_the_next_place(farmland):
    window = farmland
    window.editing.redraw.trigger()
    window.workflow.forward.trigger()
    assert at(window) == 12 and window.canvas.mapTool() is window.editing.redraw_tool
    draw(window, (6600050, 100150))
    window.workflow.forward.trigger()
    assert at(window) == 12 and "Gjør ferdig det du tegner" in message(window)


def test_the_list_follows_the_document(farmland):
    window, status = farmland, farmland.workflow.worklist_panel.status
    window.editing.use_quick_class(4)
    assert status.text() == "2 i listen"
    press(window, KEYS.Key_Space)
    assert at(window) == 12
    for _ in range(2):
        window.editing.use_quick_class(4)
        press(window, KEYS.Key_Space)
    assert message(window) == "Arbeidslisten er tom"
    window.editing.undo()
    assert len(window.workflow.worklist) == 1


def test_boundaries_can_be_in_the_list(window, farm):  # noqa: F811
    assert window.open(farm)
    search(window, "nr 2, 3")
    window.workflow.make_list.trigger()
    assert window.workspace.curve in (2, 3) and message(window).startswith("Grense ") and at(window) is None
    press(window, KEYS.Key_Z)
    assert window.workflow.worklist.approved == {window.workspace.curve}


def test_progress_is_kept_until_next_time(farmland, farm, tmp_path, monkeypatch):  # noqa: F811
    window, status = farmland, farmland.workflow.worklist_panel.status
    window.workflow.approve.trigger()
    window.workflow.forward.trigger()
    saved = tmp_path / "ny.sos"
    window.editing.use_quick_class(2)
    assert window.files.save_to(saved)
    for path in (farm, saved):
        assert window.open(path) and status.text() == "2 av 3, 1 godkjent"
        window.workflow.forward.trigger()
        assert at(window) == 12  # dit brukeren var
    # En annen liste i mellomtiden endrer ikke den første.
    search(window, "skog")
    window.workflow.make_list.trigger()
    assert at(window) == 13
    window.workflow.search_action.trigger()
    window.workflow.search.field.clear()
    window.workflow.search.search()
    window.workflow.search.standard.click()
    window.workflow.make_list.trigger()
    assert status.text() == "2 av 3, 1 godkjent" and at(window) == 12
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    window.workflow.restart.trigger()
    assert window.open(saved) and status.text() == "3 i listen"


def test_approvals_from_older_versions_are_kept(window, farm):  # noqa: F811
    beside = farm.with_name("gard.sos.ardig.json")
    beside.write_text(json.dumps({"arbeidsliste": {"11": [5000, 5000], "14": [5000, 35000]}}), encoding="utf-8")
    assert window.open(farm)
    assert window.workflow.worklist_panel._title.text() == "Jordbruksarealer"
    assert window.workflow.worklist.approved == {11, 14}
    press(window, KEYS.Key_Space)
    assert at(window) == 12
    assert window.open(farm) and window.workflow.worklist.approved == {11, 14}


def test_progress_follows_the_file_to_another_machine(farmland, farm, tmp_path, monkeypatch):  # noqa: F811
    window, status = farmland, farmland.workflow.worklist_panel.status
    window.workflow.approve.trigger()
    beside = farm.with_name("gard.sos.ardig.json")
    # Ingen stier eller navn fra maskinen følger med.
    assert str(tmp_path) not in beside.read_text("utf-8") and not (tmp_path / "fremdrift").exists()
    other = tmp_path / "annen maskin"
    other.mkdir()
    for file in (farm, beside):
        (other / file.name).write_bytes(file.read_bytes())
    assert window.open(other / farm.name) and status.text() == "1 av 3, 1 godkjent"

    # Kan den ikke skrives der, huskes det på maskinen, og det nyeste gjelder.
    write = progress.write_file

    def refuse(path, data):
        if path.parent == other:
            raise PermissionError("skrivebeskyttet")
        write(path, data)

    monkeypatch.setattr(progress, "write_file", refuse)
    window.workflow.forward.trigger()
    assert "huskes bare på denne maskinen" in message(window)
    window.workflow.approve.trigger()
    assert message(window) == "Flate 12 er godkjent"
    assert window.open(other / farm.name) and status.text() == "2 av 3, 2 godkjent"
    monkeypatch.setattr(progress, "write_file", write)
    window.workflow.forward.trigger()
    assert list((tmp_path / "fremdrift").iterdir()) == []
    (other / beside.name).write_text("ødelagt", encoding="utf-8")
    assert window.open(other / farm.name) and window.workflow.worklist is None


def test_a_file_without_a_specification_can_have_a_list(window, farm):  # noqa: F811
    farm.write_text(farm.read_text("utf-8").replace("ArealressursFlate", "Annet"), encoding="utf-8")
    assert window.open(farm)
    assert window.workflow.worklist_panel._hint.isVisible() and not window.workflow.worklist_panel.suggestion.isVisible()
    search(window, "artype 21")
    window.workflow.make_list.trigger()
    assert at(window) == 11


def listed(window):
    model = window.workflow.worklist_panel.objects.model()
    return [model.data(model.index(row)) for row in range(model.rowCount())]


def marked(window):
    """Antall merkede objekter i kartet."""
    return sum(layer.featureCount() for layer in window.canvas.layers() if layer.name() == "Godkjent")


def test_the_panel_lists_the_objects_and_goes_to_the_clicked_one(farmland):
    window, objects = farmland, farmland.workflow.worklist_panel.objects
    assert [line.split(":")[0].strip() for line in listed(window)] == ["11", "12", "14"]
    press(window, KEYS.Key_Z)
    assert listed(window)[0].startswith("✓") and not listed(window)[1].startswith("✓")
    QTest.mouseClick(objects.viewport(), Qt.MouseButton.LeftButton, pos=objects.visualRect(objects.model().index(2)).center())
    assert at(window) == 14 and objects.currentIndex().row() == 2


def test_approved_objects_are_marked_in_the_map(farmland):
    window, action = farmland, farmland.workflow.approved_action
    assert action.isChecked() and marked(window) == 0
    press(window, KEYS.Key_Z)
    assert marked(window) == 1
    press(window, KEYS.Key_Z, Qt.KeyboardModifier.ShiftModifier)
    assert not action.isChecked() and marked(window) == 0
    action.trigger()
    assert marked(window) == 1
    window.view.plain.trigger()
    assert marked(window) == 0
    window.view.plain.trigger()
    press(window, KEYS.Key_Z)
    assert marked(window) == 0
