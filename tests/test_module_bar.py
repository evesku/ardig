"""Raden til venstre med modulene i ARDig."""

import pytest

pytest.importorskip("qgis.PyQt")

from conftest import delete_window  # noqa: E402
from qgis.core import QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402

from ardig.gui.settings.docks import STATE, VERSION  # noqa: E402
from ardig.gui.window import Window  # noqa: E402

NAMES = ["Filer", "Redigering", "Kontroll", "Arbeidsflyt", "Visning", "Visualisering", "Innstillinger"]


def entries(window, name):
    return window.module_bar.buttons[name].menu().actions()


def test_all_seven_modules_are_shown_to_the_left(window):
    bar = window.module_bar
    assert list(bar.buttons) == NAMES
    assert all(button.isVisible() and button.text() == name for name, button in bar.buttons.items())
    assert window.toolBarArea(bar) == Qt.ToolBarArea.LeftToolBarArea and bar.x() == 0
    last = bar.buttons[NAMES[-1]]
    assert last.geometry().bottom() < bar.height() and bar.width() < 130


def test_the_menus_have_every_function_and_panel_once(window):
    listed = [action for name in NAMES for action in entries(window, name)]
    for module in window.modules:
        for function in module.functions:
            assert listed.count(function.action) == function.listed
        names = [action.text() for action in entries(window, module.name)]
        assert all(page.name in names for page in module.pages)
    panels = {panel.key for panel in window.settings.panels.all.values()}
    assert {page.key for module in window.modules for page in module.pages} == panels


def test_a_function_in_the_menu_is_the_same_as_the_button(window):
    split = next(action for action in entries(window, "Redigering") if action.text() == "Del flate")
    split.trigger()
    assert window.canvas.mapTool() is window.editing.split_tool
    assert window._bar.widgetForAction(split).isChecked()


def test_a_panel_in_the_menu_comes_forward(window):
    panels = window.settings.panels
    panel = panels.of(window.control.topology)
    panel.hide()
    next(action for action in entries(window, "Kontroll") if action.text() == "Topologi").trigger()
    assert panel.isVisible() and not panel.visibleRegion().isEmpty()


def test_the_bar_is_added_to_a_layout_from_before_it_existed(window, application):
    bar = window.module_bar
    window.removeToolBar(bar)
    QgsSettings().setValue(STATE, window.saveState(VERSION))
    again = Window()
    try:
        again.resize(1422, 700)
        again.show()
        application.processEvents()
        assert again.toolBarArea(again.module_bar) == Qt.ToolBarArea.LeftToolBarArea
        assert again.module_bar.isVisible() and again.module_bar.x() == 0
        assert again._view_bar.y() > again._bar.y()
    finally:
        delete_window(again)
