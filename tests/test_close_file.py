"""Lukke filen uten å lukke vinduet. Hoppes over uten QGIS."""

import gc
import weakref

import pytest

pytest.importorskip("qgis.gui")

from conftest import FILE, delete_now  # noqa: E402
from qgis.core import QgsProject  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox  # noqa: E402
from test_gui import move_point  # noqa: E402

from ardig.gui.window import Window  # noqa: E402


def state(window) -> dict:
    """Det brukeren ser og kan gjøre."""
    panels = window.settings.panels.all.values()
    return {
        "knapper": {key: (c.action.isEnabled(), c.action.isVisible()) for key, c in window.settings.shortcuts.commands.items()},
        "paneler": [(p.name, p.status, p.shown, p.visibleRegion().isEmpty()) for p in panels],
        "arbeidsliste": (window.workflow.worklist_panel._title.text(), window.workflow.worklist_panel.status.text()),
        "arbeid": window.workflow.worklist_panel._bar.value(),
        "skanning": (window.workflow.scan_panel.status.text(), window.workflow.scan_panel.overview.isVisibleTo(window)),
        "merknader": window.control.remarks.count,
        "treff": len(window.workflow.search.hits),
        "klasser": window.editing.quick.list.count(),
        "tegnforklaring": window.view.legend.count(),
        "registrering": (window.editing.registration.use.isEnabled(), len(window.editing.registration.choices)),
        "fil": (window.files.label.text(), window.files.label.button.isVisibleTo(window), window.windowTitle()),
        "kartlag": len(window.canvas.layers()),
        "bakgrunn": window.canvas.canvasColor().name(),
        "sammenlign": window.visualisation.compare.isVisibleTo(window),
    }


def edit(window) -> None:
    move_point(window, (6600060, 100099), (6600060, 100080))
    assert window.workspace.session.modified


def answer(monkeypatch, name) -> None:
    monkeypatch.setattr(QMessageBox, "question", lambda *args: getattr(QMessageBox.StandardButton, name))


def test_window_looks_as_before_a_file_was_opened(window, application):
    fresh = Window()
    fresh.resize(1422, 700)
    fresh.show()
    application.processEvents()
    before = state(fresh)
    fresh.dispose()
    fresh.deleteLater()
    window.editing.island.trigger()
    window.workflow.scan_action.trigger()
    window.workflow.search.field.setText("fulldyrka")
    window.workflow.search.search()
    QTest.mouseClick(window.files.label.button, Qt.MouseButton.LeftButton)
    application.processEvents()
    assert window.workspace.session is None and window.isVisible()
    assert state(window) == before
    assert "er lukket" in window.statusBar().currentMessage()
    assert not [l for l in QgsProject.instance().mapLayers().values() if l.name() == "Flater"]


def test_every_key_is_harmless_after_closing(window, application, monkeypatch):
    assert window.close_file() and not window.close_file()
    monkeypatch.setattr("ardig.gui.files.module.QFileDialog.getOpenFileName", lambda *args: ("", ""))
    QTest.mouseMove(window.canvas.viewport())
    skip = {"apne", "hurtigtaster", "tema"}
    assert not window.editing.split.isEnabled() and not window.files.close_action.isEnabled()
    for key, command in window.settings.shortcuts.commands.items():
        if key not in skip and command.action.isEnabled():
            command.action.trigger()
            application.processEvents()
    QTest.mouseClick(window.canvas.viewport(), Qt.MouseButton.LeftButton)
    assert window.workspace.session is None


def test_file_can_be_opened_again(window):
    original = FILE.read_bytes()
    window.close_file()
    assert window.open(FILE)
    assert window.files.label.button.isVisibleTo(window) and window.workspace.layers.surfaces.featureCount() == 3
    edit(window)
    assert FILE.read_bytes() == original


def test_cancel_keeps_the_file_and_the_changes(window, monkeypatch, backups):
    edit(window)
    window.files.backup.write()
    answer(monkeypatch, "Cancel")
    assert not window.close_file()
    assert window.workspace.session.modified and list(backups.glob("*.sos"))


def test_discard_closes_and_removes_the_backup(window, monkeypatch, backups):
    edit(window)
    window.files.backup.write()
    answer(monkeypatch, "Discard")
    assert window.close_file()
    assert window.workspace.session is None and list(backups.iterdir()) == []


@pytest.mark.parametrize("chosen", [True, False])
def test_save_closes_only_when_the_file_was_written(window, monkeypatch, tmp_path, chosen):
    out = tmp_path / "ny.sos"
    edit(window)
    expected = window.workspace.session.document.to_bytes()
    answer(monkeypatch, "Save")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(out) if chosen else "", ""))
    assert window.close_file() is chosen
    assert (window.workspace.session is None) is chosen
    assert not chosen or out.read_bytes() == expected


def test_closing_releases_the_document(window):
    document = weakref.ref(window.workspace.session.document)
    window.close_file()
    delete_now()
    gc.collect()
    assert document() is None


def test_cross_stays_beside_the_name_in_a_narrow_window(window, application):
    for width in (900, 1000, 1400):
        window.resize(width, 700)
        application.processEvents()
        label = window.files.label
        text, place = label._shown()
        assert text and label.button.x() >= place.right()
        assert label.rect().contains(label.button.geometry())
