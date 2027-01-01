"""Panelene som hører til en åpen modul."""

import pytest

pytest.importorskip("qgis.PyQt")

from qgis.core import QgsApplication, QgsSettings  # noqa: E402

from ardig.gui.settings.docks import MINIMISED  # noqa: E402


def panel(window, key):
    return window.settings.panels.all[key]


def toggle(window, name):
    window.module_tools.toggle(name)
    QgsApplication.processEvents()


def marked(window):
    return {key for key, p in window.settings.panels.all.items() if p.header.property("marked")}


def test_an_opened_module_marks_its_panel_and_gives_it_the_column(window):
    toggle(window, "Kartlag")
    assert marked(window) == {"kartlag"}
    assert panel(window, "arbeidsliste").minimised and not panel(window, "egenskaper").minimised
    toggle(window, "Kartlag")
    assert not marked(window) and not panel(window, "arbeidsliste").minimised


def test_a_hidden_or_covered_panel_comes_forward_and_goes_back(window):
    panel(window, "topologi").hide()
    QgsApplication.processEvents()
    toggle(window, "Topologi")
    assert panel(window, "topologi").shown and not panel(window, "topologi").visibleRegion().isEmpty()
    toggle(window, "Topologi")
    assert not panel(window, "topologi").shown
    toggle(window, "Kontroll")
    assert not panel(window, "merknader").visibleRegion().isEmpty()
    toggle(window, "Kontroll")
    assert not panel(window, "arbeidsliste").visibleRegion().isEmpty()


def test_the_panel_button_hides_and_shows_the_panel(window):
    toggle(window, "Kartlag")
    (button,) = window.module_tools.rows["Kartlag"].panel_buttons
    assert button.text() == "Panelet Kartlag" and button.isChecked()
    button.click()
    assert not panel(window, "kartlag").shown and not button.isChecked()
    button.click()
    assert panel(window, "kartlag").shown and button.isChecked()


def test_what_the_user_changes_meanwhile_stays(window):
    toggle(window, "Kartlag")
    panel(window, "arbeidsliste").toggle()
    panel(window, "arbeidsliste").toggle()
    toggle(window, "Kartlag")
    assert panel(window, "arbeidsliste").minimised


def test_the_saved_layout_is_the_one_without_the_modules(window):
    toggle(window, "Kartlag")
    window.settings.panels.save()
    assert QgsSettings().value(MINIMISED) == "[]"
    assert panel(window, "arbeidsliste").minimised and marked(window) == {"kartlag"}
