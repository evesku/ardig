"""Velge hvilken av SOSI-filene i «Kartlag» det skal digitaliseres i. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox  # noqa: E402
from test_gui import move_point  # noqa: E402


@pytest.fixture
def other(window, tmp_path):
    """En annen SOSI-fil, som er støttelag og valgt i listen."""
    path = tmp_path / "nabo.sos"
    path.write_bytes(FILE.read_bytes())
    window.visualisation.background.add_file(path)
    return path


def names(window) -> list[str]:
    return [name for name, _ in window.visualisation.background.rows]


def press(window) -> None:
    QTest.mouseClick(window.visualisation.background._digitise, Qt.MouseButton.LeftButton)


def edit(window, east=100080) -> None:
    move_point(window, (6600060, 100099 if east == 100080 else 100080), (6600060, east))
    assert window.workspace.session.modified


def answer(monkeypatch, name) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *args: getattr(QMessageBox.StandardButton, name))


def test_the_chosen_file_and_the_open_one_change_places(window, other):
    assert names(window)[:2] == ["nabo", "to_flater.sos"]
    window.canvas.zoomByFactor(0.5)
    extent = window.canvas.extent()
    press(window)
    assert window.workspace.session.path == other
    assert names(window)[:2] == ["to_flater", "nabo.sos"]
    assert [layer.name() for layer in window.visualisation.background.above] == ["to_flater"] * 2
    assert window.canvas.extent() == extent
    assert window.visualisation.background._style.isEnabled()  # filen som ble byttet ut, er valgt i listen
    assert window.files.label.text() == "nabo.sos"
    assert "Digitaliserer i nabo.sos" in window.statusBar().currentMessage()
    press(window)
    assert window.workspace.session.path == FILE and names(window)[:2] == ["nabo", "to_flater.sos"]


def test_only_sosi_files_can_be_chosen(window, other):
    panel = window.visualisation.background
    assert panel._digitise.isEnabled()
    for name in ("to_flater.sos", "Norge i bilder"):
        (item,) = panel._list.findItems(name, Qt.MatchFlag.MatchExactly)
        panel._list.setCurrentItem(item)
        assert not panel._digitise.isEnabled()


@pytest.mark.parametrize("choice", ["Cancel", "Discard"])
def test_the_user_is_asked_about_changes(window, other, monkeypatch, choice):
    edit(window)
    session = window.workspace.session
    answer(monkeypatch, choice)
    press(window)
    assert (window.workspace.session is session) == (choice == "Cancel")
    assert names(window)[:2] == (["nabo", "to_flater.sos"] if choice == "Cancel" else ["to_flater", "nabo.sos"])


def test_saved_changes_are_shown_and_saving_continues_in_the_same_file(window, other, monkeypatch, tmp_path):
    target = tmp_path / "mitt.sos"
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: asked.append(1) or (str(target), ""))
    answer(monkeypatch, "Save")
    edit(window)
    press(window)
    assert target.is_file() and names(window)[:2] == ["mitt", "nabo.sos"]
    press(window)
    assert window.workspace.session.path == target and not window.workspace.session.modified
    before = target.read_bytes()
    edit(window, 100070)
    assert window.files.save() and len(asked) == 1
    assert target.read_bytes() != before and not window.workspace.session.modified


def test_a_file_that_was_not_made_by_ardig_is_never_overwritten(window, other, monkeypatch):
    press(window)
    edit(window)
    content = other.read_bytes()
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[2]))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(other), ""))
    assert not window.files.save()
    assert "overskrives" in errors[0] or "overskrevet" in errors[0]
    assert other.read_bytes() == content


def test_a_file_changed_by_others_must_be_saved_as_a_new_one(window, other, monkeypatch, tmp_path):
    target = tmp_path / "mitt.sos"
    edit(window)
    assert window.files.save_to(target)
    press(window)
    target.write_bytes(FILE.read_bytes() + b"! endret\n")
    press(window)
    assert window.workspace.session.path == target and window.files._target is None


def test_nothing_happens_when_the_file_cannot_be_read(window, other, monkeypatch):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[1]))
    other.unlink()
    press(window)
    assert errors == ["Filen kunne ikke åpnes"]
    assert window.workspace.session.path == FILE and names(window)[:2] == ["nabo", "to_flater.sos"]


def test_the_open_file_cannot_be_exchanged_with_itself(window, tmp_path):
    window.visualisation.background.add_file(FILE)
    session = window.workspace.session
    press(window)
    assert window.workspace.session is session
    assert "allerede" in window.statusBar().currentMessage()


def test_the_file_must_wait_while_something_is_drawn(window, other, monkeypatch):
    monkeypatch.setattr(type(window.editing), "drawing", property(lambda self: True))
    press(window)
    assert window.workspace.session.path == FILE
    assert "Gjør ferdig" in window.statusBar().currentMessage()
