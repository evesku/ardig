"""Panelet «Topologi» i kartvinduet."""

import pytest

pytest.importorskip("qgis.gui")

from loose_data import FRAME, curve, document, point  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import areas, click, message  # noqa: E402

from ardig import faults as f  # noqa: E402


def press(window, key, modifier=Qt.KeyboardModifier.NoModifier) -> None:
    QTest.keyClick(window.canvas, key, modifier)


def rows(window) -> list[str]:
    panel = window.topology.panel.list
    return [panel.item(row).text().strip() for row in range(panel.count())]


def opened(window, tmp_path, *groups):
    path = tmp_path / "feil.sos"
    document(FRAME, *groups).write(path)
    assert window.open(path)
    window.canvas.refresh()
    return window.topology.panel


@pytest.fixture
def panel(window, tmp_path):
    """To glipper på 40 cm, og en smal rest med to grenser å velge mellom."""
    return opened(
        window,
        tmp_path,
        curve(2, (0, 5000), (9960, 5000)),
        curve(3, (0, 12000), (9960, 12000)),
        curve(4, (0, 16000), (10000, 16000)),
        curve(5, (0, 16000), (5000, 16010), (10000, 16000)),
        *(point(10 + number, 5000, east) for number, east in enumerate((2000, 8000, 14000, 18000))),
    )


def test_faults_are_listed_by_kind_when_the_user_asks(window, panel):
    assert panel.faults is None and not panel.list.isVisibleTo(window)
    press(window, Qt.Key.Key_O)
    assert panel.isVisible()
    assert rows(window)[0] == "▸ Glippe (2)" and "▸ Smal rest (1)" in rows(window)
    assert panel.status.text().startswith(f"{len(panel.faults)} feil, ")
    assert panel._rings.numberOfVertices() == len(panel.faults)
    assert not window.workspace.session.modified and not panel.fix_button.isVisible()


def test_fix_is_shown_in_the_map_before_it_is_done(window, panel):
    before = window.workspace.session.document
    press(window, Qt.Key.Key_J)
    assert message(window) == "Grense 2 mangler 0,40 m på å møte en annen"
    assert rows(window)[:3] == ["▾ Glippe (2)", *[fault.message for fault in panel.faults[:2]]]
    assert window.canvas.scale() <= 150 * 1.02
    assert window.canvas.extent().center().x() == pytest.approx(100050, abs=0.1)
    # Den gamle linjen er rød og den nye blå. Ingenting er endret ennå.
    assert panel._old.numberOfVertices() == 2 and panel._new.numberOfVertices() == 2
    assert window.workspace.session.document is before and panel.fix_button.text() == "Knytt sammen"

    press(window, Qt.Key.Key_Y)
    assert window.workspace.session.document.by_serial[2].coordinates[-1] == (10000, 5000)
    assert message(window) == "Rettet: Grense 2 mangler 0,40 m på å møte en annen"
    # Den neste vises med en gang, men listen er ikke kontrollert på nytt ennå.
    assert panel._chosen.message.startswith("Grense 3") and panel._steps
    window.editing.undo()
    assert window.workspace.session.document is before


def test_next_fix_is_ready_after_the_recheck(window, panel):
    press(window, Qt.Key.Key_J)
    press(window, Qt.Key.Key_Y)
    panel._timer.timeout.emit()
    assert not panel.stale and panel._chosen.message.startswith("Grense 3") and panel._steps
    press(window, Qt.Key.Key_Y)
    panel._timer.timeout.emit()
    assert f.GAP not in {fault.kind for fault in panel.faults}


def test_all_of_a_kind_are_fixed_together_in_one_step(window, panel):
    before = window.workspace.session.document
    press(window, Qt.Key.Key_O)
    panel.list.itemClicked.emit(panel.list.item(0))
    assert panel.fix_button.text() == "Rett 2 samlet" and panel._new.numberOfVertices() == 4
    panel.fix_button.click()
    assert f.GAP not in {fault.kind for fault in panel.faults} and message(window) == "Glippe: rettet samlet"
    window.editing.undo()
    assert window.workspace.session.document is before


def test_user_chooses_between_fixes(window, panel):
    press(window, Qt.Key.Key_O)
    panel.choose(next(fault for fault in panel.faults if fault.kind is f.SLIVER))
    first = list(panel._steps)
    assert len(panel._group.buttons()) == 2 and panel.fix_button.text() == "Rett"
    press(window, Qt.Key.Key_U)
    assert panel._steps != first and panel._group.checkedId() == 1
    press(window, Qt.Key.Key_Y)
    assert len({4, 5} & window.workspace.session.document.by_serial.keys()) == 1


def test_old_faults_are_never_fixed_after_another_change(window, panel):
    press(window, Qt.Key.Key_J)
    window.workspace.session.run("slett", {"objekt": [2]})
    window.workspace.edited.emit(window.workspace.session.previous)
    assert panel.stale and panel.status.text() == "Filen er endret siden feilene ble funnet"
    changed = window.workspace.session.document
    press(window, Qt.Key.Key_Y)
    assert window.workspace.session.document is changed and not panel.stale
    assert all("Grense 2 " not in fault.message for fault in panel.faults)


def test_tolerance_is_remembered_and_finds_again(window, panel):
    press(window, Qt.Key.Key_O)
    panel.tolerance.setValue(0.25)
    kinds = [fault.kind for fault in panel.faults]
    assert f.GAP not in kinds and kinds.count(f.LOOSE) == 2
    from ardig.gui.topology.topology_panel import TopologyPanel

    again = TopologyPanel(window.canvas, *window.topology._actions)
    assert again.tolerance.value() == 0.25
    again.deleteLater()


def test_from_faults_to_surfaces(window, panel):
    press(window, Qt.Key.Key_O)
    for _ in range(20):
        if not panel.faults:
            break
        press(window, Qt.Key.Key_J)
        press(window, Qt.Key.Key_Y)
        panel.find()
    assert panel.faults == [] and panel.status.text() == "Ingen feil i topologien"
    window.editing.form.trigger()
    assert len(areas(window)) == 4 and not window.editing._incomplete


def test_hidden_file_cannot_be_repaired_and_has_no_marks(window, panel):
    press(window, Qt.Key.Key_J)
    window.visualisation.hide_file.trigger()
    assert not window.topology.fix_fault.isEnabled() and not panel._rings.isVisible()
    window.visualisation.hide_file.trigger()
    assert window.topology.fix_fault.isEnabled() and panel._rings.isVisible()


def test_new_file_starts_without_the_old_faults(window, panel, tmp_path):
    press(window, Qt.Key.Key_J)
    opened(window, tmp_path, point(2, 100, 100))
    assert panel.faults is None and panel._rings.numberOfVertices() == 0 and not panel._steps
    press(window, Qt.Key.Key_J)
    assert message(window) == "Ingen feil i topologien"


def test_loose_ends_are_joined_by_pointing(window, tmp_path):
    path = tmp_path / "ender.sos"
    document(curve(1, (0, 0), (5000, 4950)), curve(2, (5000, 5030), (10000, 10000))).write(path)
    assert window.open(path)
    window.canvas.refresh()
    module = window.topology
    module.join.trigger()
    assert window.canvas.mapTool() is module.join_tool and module.join.isChecked()
    click(window, 6600050, 100049.9)
    curves = [group.coordinates for group in window.workspace.session.document.groups if group.name == "KURVE"]
    assert curves[0][-1] == curves[1][0] and window.workspace.session.can_undo
    assert message(window).startswith("Knyttet sammen 2 ender")
    window.editing.stop_tool()
    assert not module.join.isChecked()


def test_everything_given_is_fixed_in_one_step(panel, window):
    window.topology.check.trigger()
    before = window.workspace.session.document
    safe = sum(bool(fault.safe) for fault in panel.faults)
    assert safe and panel.all_button.isVisible()
    window.topology.fix_everything.trigger()
    assert message(window).startswith("Rettet ") and not [fault for fault in panel.faults if fault.safe]
    assert not panel.all_button.isVisible()
    window.editing.undo()
    assert window.workspace.session.document is before
