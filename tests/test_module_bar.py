"""Raden til venstre med modulene i ARDig."""

import pytest

pytest.importorskip("qgis.PyQt")

from conftest import delete_window  # noqa: E402
from qgis.core import QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QToolBar  # noqa: E402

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


def test_a_tool_from_the_menu_marks_the_module_until_it_ends(window):
    button = window.module_bar.buttons["Redigering"]
    assert not button.property("active")
    split = next(action for action in entries(window, "Redigering") if action.text() == "Del flate")
    split.trigger()
    assert window.canvas.mapTool() is window.editing.split_tool
    assert split.isChecked() and button.property("active")
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not split.isChecked() and not button.property("active")


def test_every_module_fits_in_a_low_window(window, application):
    window.resize(900, 100)  # Vinduet blir så lavt som det kan bli.
    application.processEvents()
    bar = window.module_bar
    assert all(button.isVisible() and bar.rect().contains(button.geometry()) for button in bar.buttons.values())


def test_the_file_name_is_at_the_bottom(window):
    label = window.files.label
    assert window.statusBar().isAncestorOf(label) and label.isVisible()
    assert label.text() == window.workspace.session.path.name
    window.editing.use_quick_class(1)
    window.workspace.select(next(iter(window.workspace.layers.areas)))
    window.editing.use_quick_class(9)
    assert label.text().endswith("endret")


def test_a_panel_in_the_menu_comes_forward(window):
    panels = window.settings.panels
    panel = panels.of(window.control.topology)
    panel.hide()
    next(action for action in entries(window, "Kontroll") if action.text() == "Topologi").trigger()
    assert panel.isVisible() and not panel.visibleRegion().isEmpty()


def test_the_bar_is_added_to_a_layout_from_before_it_existed(window, application):
    bar = window.module_bar
    window.removeToolBar(bar)
    for name in ("verktoylinje", "visning"):  # De to linjene som sto øverst før.
        window.addToolBar(name).setObjectName(name)
    QgsSettings().setValue(STATE, window.saveState(VERSION))
    again = Window()
    try:
        again.resize(1422, 700)
        again.show()
        application.processEvents()
        assert again.toolBarArea(again.module_bar) == Qt.ToolBarArea.LeftToolBarArea
        assert again.module_bar.isVisible() and again.module_bar.x() == 0
        assert again.findChildren(QToolBar) == [again.module_bar] and again.module_bar.y() == 0
    finally:
        delete_window(again)


def test_every_module_opens_with_its_key(window, application):
    window.canvas.setFocus()
    buttons = list(window.module_bar.buttons.values())
    for number, button in enumerate(buttons, 1):
        key = next(child for child in button.children() if child.objectName() == "key")
        assert key.isVisible() and key.text() == f"Alt+{number}" and button.rect().contains(key.geometry())
    QTest.keyClick(window.canvas, Qt.Key.Key_5, Qt.KeyboardModifier.AltModifier)
    menu = buttons[4].menu()
    assert menu.isVisible() and buttons[4].isDown() and menu.activeAction() is window.view.plain
    QTest.keyClick(menu, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    menu = buttons[1].menu()
    assert menu.isVisible() and not buttons[4].menu().isVisible() and not buttons[4].isDown()
    assert menu.activeAction() is window.editing.split  # «Angre» og «Gjør om» kan ikke brukes ennå.
    QTest.keyClick(menu, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    assert not menu.isVisible() and not buttons[1].isDown()


def test_a_function_is_chosen_from_the_keyboard(window):
    window.canvas.setFocus()
    QTest.keyClick(window.canvas, Qt.Key.Key_2, Qt.KeyboardModifier.AltModifier)
    menu = window.module_bar.buttons["Redigering"].menu()
    assert menu.isVisible()
    QTest.keyClick(menu, Qt.Key.Key_Return)
    assert not menu.isVisible() and window.canvas.mapTool() is window.editing.split_tool


def test_shortcuts_work_while_a_menu_is_open(window):
    menu, settings = window.module_bar.buttons["Redigering"].menu(), window.module_bar.buttons["Innstillinger"].menu()
    split, plain = window.editing.split, window.view.plain
    window.module_bar.functions[1].action.trigger()
    assert menu.isVisible()
    undo = window.editing.undo_action.shortcut()
    assert not window.editing.undo_action.isEnabled()
    QTest.keySequence(menu, undo)
    assert menu.isVisible()  # Det er ingenting å angre.
    QTest.keySequence(menu, split.shortcut())
    assert not menu.isVisible() and window.canvas.mapTool() is window.editing.split_tool
    # Tasten til en funksjon fra en annen modul, i en undermeny.
    window.module_bar.functions[6].action.trigger()
    inner = window.settings.panels_action.menu()
    settings.setActiveAction(window.settings.panels_action)
    inner.popup(settings.pos())
    before = plain.isChecked()
    QTest.keySequence(inner, plain.shortcut())
    assert not settings.isVisible() and not inner.isVisible() and plain.isChecked() != before


def test_module_keys_can_be_changed(window, application):
    shortcuts = window.settings.shortcuts
    shortcuts.save(shortcuts.current() | {"modul_filer": "F10", "modul_visning": "Ctrl+Alt+Shift+F11"})
    application.processEvents()
    files, view = window.module_bar.buttons["Filer"], window.module_bar.buttons["Visning"]
    keys = [next(child for child in button.children() if child.objectName() == "key") for button in (files, view)]
    assert keys[0].text() == "F10" and keys[0].isVisible() and not keys[1].isVisible()
    assert "F10" in files.toolTip() and "F11" in view.toolTip()
