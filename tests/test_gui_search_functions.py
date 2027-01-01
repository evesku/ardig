"""«Søk», feltet som finner en funksjon etter navnet."""

import pytest

pytest.importorskip("qgis.PyQt")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from ardig.gui.guide.finder import rank  # noqa: E402


@pytest.mark.parametrize("key, held", [("Key_Space", "NoModifier"), ("Key_F", "ControlModifier")])
def test_the_key_opens_the_search_and_enter_runs_the_function(window, key, held):
    QTest.keyClick(window.canvas, getattr(Qt.Key, key), getattr(Qt.KeyboardModifier, held))
    finder = window.guide.finder
    assert finder.isVisible()

    QTest.keyClicks(finder.field, "tegn om")
    assert finder.shown[0][:2] == ("Tegn om", "Redigering")
    QTest.keyClick(finder.field, Qt.Key.Key_Return)
    assert not finder.isVisible()
    assert window.editing.redraw.isChecked()


@pytest.mark.parametrize("query", ["spørring", "søk", "utvalg"])
def test_the_query_is_found_by_its_old_names(window, query):
    window.guide.search_action.trigger()
    finder = window.guide.finder
    finder.field.setText(query)
    assert finder.shown[0][0] == "Spørring"


def test_a_function_that_cannot_be_used_does_nothing(window):
    window.close_file()
    window.guide.search_action.trigger()
    finder = window.guide.finder
    finder.field.setText("lagre som")
    QTest.keyClick(finder.field, Qt.Key.Key_Return)
    assert finder.isVisible()
    QTest.keyClick(finder.field, Qt.Key.Key_Escape)
    assert not finder.isVisible()


def test_the_button_shows_the_key_and_opens_the_search(window):
    button = window.module_bar.bottom["Søk"]
    key = next(child for child in button.children() if child.objectName() == "key")
    assert key.isVisible() and key.text() == "Space"
    button.click()
    assert window.guide.finder.isVisible()


def test_ctrl_e_asks_about_the_objects(window):
    assert window.workflow.search_action.shortcut().toString() == "Ctrl+E"


def test_ranking():
    assert rank("", "Tegn om", "") == 0
    assert rank("tegn", "Tegn om", "") == 0
    assert rank("flate", "Del flate", "") == 1
    assert rank("redigering", "Del flate", "Redigering") == 2
    assert rank("xyz", "Del flate", "Redigering") is None
