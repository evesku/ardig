"""Søket i kartvinduet. Hoppes over uten QGIS."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from conftest import FILE  # noqa: E402

from ardig.gui.search_panel import recent  # noqa: E402

KEYS = Qt.Key


@pytest.fixture
def search(window):
    window._search_action.trigger()
    return window._search


@pytest.fixture
def classed(window, tmp_path):
    """Filen med hele klasser på flatene, så de kan endres."""
    data = FILE.read_bytes()
    for code, rest in ((b"21", (98, 98, 44)), (b"30", (31, 13, 44)), (b"60", (39, 11, 45))):
        new = b"..ARTYPE %s\n..ARTRESLAG %d\n..ARSKOGBON %d\n..ARGRUNNF %d\n" % (code, *rest)
        data = data.replace(b"..ARTYPE %s\n" % code, new)
    file = tmp_path / "klasser.sos"
    file.write_bytes(data)
    assert window.open(file)
    window._search_action.trigger()
    return window._search


def write(search, text):
    search.field.selectAll()
    QTest.keyClicks(search.field, text)
    search.search()


def serials(search):
    return [record.group.serial for record in search.hits.records]


def chosen(window):
    return [window.session.document.groups[index].serial for index in window._chosen]


def message(window):
    return window.statusBar().currentMessage()


def test_hits_are_shown_while_typing(window, search):
    assert window._tabs.current is search and search.layers == []
    write(search, "skog eller myr")
    assert sorted(serials(search)) == [6, 7]
    assert search.title.text() == "2 treff, 9,98 daa"
    assert [layer.featureCount() for layer in search.layers] == [2]
    assert window.canvas.layers()[0] is search.layers[0]
    write(search, "nr 8")
    assert [layer.name() for layer in search.layers] == ["Treff"]
    write(search, "tullball")
    assert search.about.text() == "Forstår ikke «tullball»."
    assert search.layers == [] and window.canvas.layers()[0] is window._layers.marked


def test_enter_goes_to_the_hit_and_leaves_the_keys_to_the_map(window, search):
    write(search, "myr")
    QTest.keyClick(search.field, KEYS.Key_Return)
    assert chosen(window) == [7] and message(window) == "Treff 1 av 1"
    assert recent() == ["myr"]


def test_enter_runs_what_is_written_and_not_the_first_suggestion(window, search):
    search.field.clear()
    QTest.keyClicks(search.field, "fulldyrka")
    assert search.field.suggestions.popup().isVisible()
    QTest.keyClick(search.field.suggestions.popup(), KEYS.Key_Return)
    assert search.field.text() == "fulldyrka" and chosen(window) == [5]


def test_tab_and_arrows_use_a_suggestion(window, search):
    popup = search.field.suggestions.popup()
    write(search, "fulld")
    QTest.keyClick(search.field, KEYS.Key_Tab)
    assert search.field.text() == "Fulldyrka jord" and not popup.isVisible()
    write(search, "skog og bonitet h")
    QTest.keyClick(popup, KEYS.Key_Down)
    QTest.keyClick(popup, KEYS.Key_Return)
    assert search.field.text() == "skog og bonitet Høy" and not popup.isVisible()


def test_steps_to_boundaries_and_points(window, search):
    write(search, "grenser")
    visited = []
    for _ in range(4):
        window._next_hit.trigger()
        visited.append(search.hits.records[search.hits.row].group.serial)
        assert not search._current.asGeometry().isEmpty() and chosen(window) == []
    assert sorted(visited) == [1, 2, 3, 4]
    window._previous_hit.trigger()
    assert search.hits.records[search.hits.row].group.serial == visited[2]
    write(search, "punkter")
    window._next_hit.trigger()
    center = window.canvas.extent().center()
    assert (center.x(), center.y()) == pytest.approx((100100, 6600000), abs=0.5)


def test_all_hits_can_be_changed_together(window, classed):
    search = classed
    write(search, "skog eller myr")
    window._select_hits.trigger()
    assert sorted(chosen(window)) == [6, 7]
    window._class_actions[1].trigger()
    kinds = {serial: window.session.document.by_serial[serial].values("ARTYPE") for serial in (5, 6, 7)}
    assert kinds == {5: ["21"], 6: ["21"], 7: ["21"]}
    # De er ikke treff lenger, men fortsatt valgt.
    assert serials(search) == [] and sorted(chosen(window)) == [6, 7]
    window.undo()
    assert sorted(serials(search)) == [6, 7]
    write(search, "grenser")
    window._select_hits.trigger()
    assert message(window) == "Ingen flater i treffene å velge"


def test_selecting_all_hits_does_not_approve_them(window, classed):
    write(classed, "flater")
    window._select_hits.trigger()
    window._approve.trigger()
    assert not window._worklist.approved and chosen(window) == [5]
    window._approve.trigger()
    assert window._worklist.approved == {5}


def test_hits_follow_the_document(window, search):
    write(search, "fulldyrka jord > 10 daa")
    assert serials(search) == [5]
    window.session.run("flytt", {"kurve": 1, "punkt": 3, "til": (6600060, 100080)})
    window._show(window.session.previous)
    assert serials(search) == []
    window.undo()
    assert serials(search) == [5]


def test_escape_clears_the_search(window, search):
    write(search, "skog ")
    QTest.keyClick(search.field, KEYS.Key_Escape)
    assert search.field.text() == "" and len(search.hits) == 0 and search.layers == []


def test_search_is_reset_when_another_file_is_opened(window, search):
    write(search, "skog")
    assert window.open(FILE)
    assert search.field.text() == "" and search.layers == [] and window._search._finder is None
    write(search, "myr")
    assert serials(search) == [7]
