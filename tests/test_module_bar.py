"""Raden til venstre med modulene i ARDig."""

import pytest

pytest.importorskip("qgis.PyQt")

from conftest import delete_window  # noqa: E402
from qgis.core import QgsSettings  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QToolBar  # noqa: E402

from ardig.gui.keys import ROW_UNDER, key_text  # noqa: E402
from ardig.gui.settings.docks import STATE, VERSION  # noqa: E402
from ardig.gui.window import Window  # noqa: E402

NAMES = ["Filer", "Kartlag", "Visning", "Redigering", "Topologi", "Kontroll", "Arbeidsflyt", "Visualisering", "Innstillinger"]


def entries(window, name):
    return window.module_bar.menus[name].actions()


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
        if module is window.guide:  # «Hjelp» og «Dokumentasjon» er egne knapper, uten meny.
            continue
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
    panel = panels.of(window.topology.panel)
    panel.hide()
    next(action for action in entries(window, "Topologi") if action.text() == "Topologi").trigger()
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


def test_a_click_opens_and_closes_the_tools_above_the_map(window, application):
    button, tools = window.module_bar.buttons["Redigering"], window.module_tools
    height = window.canvas.height()
    assert not tools.isVisible() and not button.isChecked()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    application.processEvents()
    row = tools.rows["Redigering"]
    assert row.isVisible() and button.isChecked() and window.canvas.height() < height
    under_arrow = {action for function in window.editing.functions for action in function.options}
    listed = [f.action for f in window.editing.functions if f.listed and f.action not in under_arrow]
    assert [tool.defaultAction() for tool in row.buttons] == listed
    editing = window.editing
    # Bryteren for forslag står øverst, med bildemodellen under pilen.
    assert listed[:3] == [editing.undo_action, editing.redo_action, editing.suggest]
    assert row.buttons[2].menu().actions() == [editing.unclear, editing.use_model]
    split = next(tool for tool in row.buttons if tool.defaultAction() is window.editing.split)
    QTest.mouseClick(split, Qt.MouseButton.LeftButton)
    assert window.canvas.mapTool() is window.editing.split_tool and button.property("active")
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    application.processEvents()
    assert not tools.isVisible() and not button.isChecked() and window.canvas.height() == height


@pytest.mark.parametrize("width", [1100, 1280, 1920])
def test_every_tool_and_its_key_fits(window, application, width):
    for name in NAMES:
        window.module_tools.toggle(name)
    window.resize(width, 760)
    application.processEvents()
    tools = window.module_tools
    assert (window.width(), window.height()) == (width, 760) and tools.opened == NAMES
    assert window.canvas.height() >= tools.height() > 0  # Resten kan rulles fram.
    for row in tools.rows.values():
        assert row.parentWidget().rect().contains(row.geometry())
        shown = [button for button in row.buttons if not button.isHidden()]  # noen gjelder ikke filen
        places = [button.geometry() for button in shown]
        assert all(row.rect().contains(place) for place in places)
        assert not any(a.intersects(b) for i, a in enumerate(places) for b in places[:i])
        for button in shown:
            action = button.defaultAction()
            key = next(child for child in button.children() if child.objectName() == "key")
            assert key.text() == key_text(action) and button.rect().contains(key.geometry()), action.text()
            # Tasten står under navnet, så den ikke leses som en egen funksjon.
            assert key.y() >= (button.height() - ROW_UNDER) - 2, action.text()


def test_open_modules_are_remembered_in_the_order_of_the_bar(window):
    for name in ("Visning", "Filer", "Kontroll", "Kontroll"):
        window.module_tools.toggle(name)
    again = Window()
    try:
        assert again.module_tools.opened == ["Filer", "Visning"]
        assert again.module_bar.buttons["Filer"].isChecked() and not again.module_bar.buttons["Kontroll"].isChecked()
        assert again.module_tools.rows["Filer"].y() <= again.module_tools.rows["Visning"].y()
    finally:
        delete_window(again)


def test_every_module_opens_with_its_key(window):
    window.canvas.setFocus()
    for number, (name, button) in enumerate(window.module_bar.buttons.items(), 1):
        key = next(child for child in button.children() if child.objectName() == "key")
        assert key.isVisible() and key.text() == str(number) and button.rect().contains(key.geometry())
        code = getattr(Qt.Key, f"Key_{number}")
        QTest.keyClick(window.canvas, code)
        assert window.module_tools.opened == [name] and button.isChecked()
        QTest.keyClick(window.canvas, code)
        assert window.module_tools.opened == [] and not button.isChecked()


def test_digits_are_written_in_a_field(window):
    window.module_tools.toggle("Arbeidsflyt")
    field = window.workflow.search.field
    field.setFocus()
    assert field.hasFocus()
    opened = list(window.module_tools.opened)
    for number in range(1, 9):
        QTest.keyClick(field, getattr(Qt.Key, f"Key_{number}"))
    assert field.text() == "12345678" and window.module_tools.opened == opened


def test_shortcuts_still_reach_the_map_after_a_click_in_the_tools(window):
    window.canvas.setFocus()
    window.module_tools.toggle("Visning")
    row = window.module_tools.rows["Visning"]
    QTest.mouseClick(row.buttons[0], Qt.MouseButton.LeftButton)
    assert window.canvas.hasFocus()
    QTest.keySequence(window.canvas, window.editing.split.shortcut())
    assert window.canvas.mapTool() is window.editing.split_tool


def test_a_right_click_shows_the_menu(window):
    button, menu = window.module_bar.buttons["Redigering"], window.module_bar.menus["Redigering"]
    button.customContextMenuRequested.emit(button.rect().center())
    assert menu.isVisible() and not button.isChecked()
    QTest.keyClick(menu, Qt.Key.Key_4)
    assert not menu.isVisible() and window.module_tools.opened == ["Redigering"]


def test_shortcuts_work_while_a_menu_is_open(window):
    menu, settings = window.module_bar.menus["Redigering"], window.module_bar.menus["Innstillinger"]
    split, plain = window.editing.split, window.view.plain
    menu.popup(window.pos())
    assert menu.isVisible()
    undo = window.editing.undo_action.shortcut()
    assert not window.editing.undo_action.isEnabled()
    QTest.keySequence(menu, undo)
    assert menu.isVisible()  # Det er ingenting å angre.
    QTest.keySequence(menu, split.shortcut())
    assert not menu.isVisible() and window.canvas.mapTool() is window.editing.split_tool
    # Tasten til en funksjon fra en annen modul, i en undermeny.
    settings.popup(window.pos())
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
