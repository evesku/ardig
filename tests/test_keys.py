"""Hurtigtastene som står ved siden av funksjonene."""

import pytest

pytest.importorskip("qgis.gui")

from conftest import delete_window  # noqa: E402
from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtGui import QFont, QKeySequence  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from qgis.PyQt.QtWidgets import QToolButton  # noqa: E402

from ardig.gui.keys import KeyLine, key_text  # noqa: E402
from ardig.gui.editing.quick_classes import class_codes  # noqa: E402
from ardig.gui.settings.shortcuts import ShortcutDialog  # noqa: E402
from ardig.gui.theme import SIZE  # noqa: E402
from ardig.gui.window import Window  # noqa: E402


def button_key(window, action):
    (key,) = [key for button, key in window._button_keys.items() if button.defaultAction() is action]
    return key


def test_every_button_with_a_shortcut_shows_it(window, application):
    for width in (900, 1280, 1920, 2600):
        window.resize(width, 700)
        application.processEvents()
        shown = 0
        for button in window.findChildren(QToolButton):
            action = button.defaultAction()
            if not action or action.shortcut().isEmpty() or button.objectName() == "closefile":
                continue
            key = window._button_keys[button]
            assert key.text() == action.shortcut().toString(), action.text()
            if button.isVisible():
                shown += 1
                assert key.isVisible() and button.rect().contains(key.geometry()), (width, action.text())
        assert shown >= 8


def test_shown_keys_follow_what_the_user_chooses(window, application):
    key, line = button_key(window, window.workflow.approve), window.editing.quick.findChild(KeyLine)
    narrow = key.parentWidget().sizeHint().width()
    window.settings.shortcuts.save(window.settings.shortcuts.current() | {"godkjenn": "Ctrl+Shift+D", "hent_klasse": "", "gjenta_klasse": "F10"})
    application.processEvents()
    assert key.text() == "Ctrl+Shift+D" and key.parentWidget().sizeHint().width() > narrow
    assert key.parentWidget().rect().contains(key.geometry())
    fetch, repeat = (part[0] for part in line._parts)
    assert not fetch.isVisible() and repeat.isVisible() and repeat.text() == "F10"
    window.settings.shortcuts.save(window.settings.shortcuts.current() | {"godkjenn": "", "gjenta_klasse": ""})
    assert key.text() == "" and not line.isVisible()


def test_search_field_shows_the_key_until_it_is_used(window, application):
    window.settings.panels.show_page(window.workflow.search)
    key = next(child for child in window.workflow.search.field.children() if child.objectName() == "key")
    assert key.isVisible() and key.text() == "Ctrl+E"
    window.workflow.search.field.setText("myr")
    assert not key.isVisible()
    make = next(child for child in window.workflow.search._main.children() if child.objectName() == "key")
    assert make.text() == "Ctrl+Enter"


@pytest.mark.parametrize(
    "values, expected",
    [(("21", "98", "98", "45"), "21, 98, 98, 45"), (("21", "98", "", "44"), "21, 98, –, 44"), (("21",), "21, –, –, –")],
)
def test_codes_show_what_is_missing(window, values, expected):
    assert class_codes(window.editing.quick.rule, values) == expected


@pytest.mark.parametrize(
    "query, expected",
    [
        ("flate", {"del", "ny_flate", "sla_sammen", "overflatemodell"}),
        ("ny fl", {"ny_flate"}),
        ("shift+f8", {"forrige_merknad"}),
        ("ctrl + f", {"finn_funksjon"}),
        ("ctrl+e", {"sok"}),
        ("mellomrom", {"finn_funksjon"}),
        ("f7", {"neste_i_listen"}),
        ("ctrl+enter", {"lag_arbeidsliste"}),
        ("page up", {"zoom_inn"}),
        ("pgdown", {"zoom_ut"}),
        ("finnes ikke", set()),
    ],
)
def test_shortcuts_can_be_searched_by_name_and_key(window, query, expected):
    dialog = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    dialog.show()
    dialog.find.setText(query)
    shown = {key for key, row in dialog.rows.items() if row.isVisible()}
    assert expected <= shown and len(shown) < len(expected) + 5
    assert dialog._nothing.isVisible() == (not expected)
    dialog.find.clear()
    assert all(row.isVisible() for row in dialog.rows.values())
    dialog.reject()


def test_a_key_match_comes_first_and_follows_unsaved_changes(window):
    dialog = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    dialog.show()

    def first():
        return next(key for key, row in dialog.rows.items() if row is dialog._layout.itemAt(0).widget())

    QTest.keyClicks(dialog.find, "s")
    assert first() == "sla_sammen" and not dialog.rows["punkter"].isVisible()
    QTest.keyClick(dialog.find, Qt.Key.Key_F8)  # tasten kan trykkes i stedet for å skrives
    assert dialog.find.text() == "F8" and first() == "neste_merknad"
    dialog.edits["punkter"].setKeySequence(QKeySequence("F10"))
    dialog.find.setText("F10")
    assert first() == "punkter"
    # Det som er skjult av søket, blir også lagret.
    assert dialog.chosen().keys() == window.settings.shortcuts.defaults.keys()
    QTest.keyClick(dialog.find, Qt.Key.Key_Escape)
    assert dialog.isVisible() and not dialog.find.text()
    dialog.reject()


def test_page_up_and_down_also_zoom(window):
    for key, larger in ((Qt.Key.Key_PageUp, False), (Qt.Key.Key_PageDown, True)):
        before = window.canvas.scale()
        QTest.keyClick(window.canvas, key)
        assert window.canvas.scale() == pytest.approx(before * 2 if larger else before / 2)
    assert key_text(window.view.zoom_in) == "Ctrl++"
    assert "PgUp" in window.view.zoom_in.toolTip()


def test_a_chosen_key_goes_before_the_alternative(window):
    window.settings.shortcuts.save(window.settings.shortcuts.current() | {"punkter": "PgUp"})
    scale, shown = window.canvas.scale(), window.view.vertices.isChecked()
    QTest.keyClick(window.canvas, Qt.Key.Key_PageUp)
    assert window.canvas.scale() == scale and window.view.vertices.isChecked() != shown
    assert "PgUp" not in window.view.zoom_in.toolTip()


def test_both_keys_can_be_changed(window):
    dialog = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    dialog.show()
    first, second = dialog.edits["zoom_inn"], dialog.edits["zoom_inn#2"]
    assert (first.keySequence().toString(), second.keySequence().toString()) == ("Ctrl++", "PgUp")
    assert "punkter#2" not in dialog.edits
    second.setKeySequence(QKeySequence("Ctrl++"))
    assert dialog.problem.text() == "Ctrl++ er valgt to ganger for Zoom inn." and not dialog.save_button.isEnabled()
    second.setKeySequence(QKeySequence("P"))
    assert dialog.problem.text() == "P er valgt for både Punkter og Zoom inn."
    first.setKeySequence(QKeySequence("F10"))
    second.setKeySequence(QKeySequence("F11"))
    dialog.edits["zoom_ut#2"].setKeySequence(QKeySequence())
    dialog.save_button.click()
    assert [key.toString() for key in window.view.zoom_in.shortcuts()] == ["F10", "F11"]
    assert [key.toString() for key in window.view.zoom_out.shortcuts()] == ["Ctrl+-"]
    for key in (Qt.Key.Key_F10, Qt.Key.Key_F11):
        before = window.canvas.scale()
        QTest.keyClick(window.canvas, key)
        assert window.canvas.scale() == pytest.approx(before / 2)

    again = ShortcutDialog(window.settings.shortcuts, window.settings.theme, window)
    assert again.edits["zoom_inn#2"].keySequence().toString() == "F11"
    again.reset_button.click()
    assert again.edits["zoom_inn#2"].keySequence().toString() == "PgUp"
    again.reject()


def test_all_buttons_have_the_same_font_size(application, backups):
    """Skriftene i systemet skal ikke slå gjennom på noen av knappene."""
    original = application.font()
    system = QFont(original)
    system.setPointSizeF(13)
    application.setFont(system)
    window = Window()
    try:
        window.show()
        for width in (1300, 2600):
            window.resize(width, 700)
            application.processEvents()
            application.setFont(system, "QToolButton")  # Systemet kan melde fra om skriften på nytt.
            assert {button.font().pointSizeF() for button in window.findChildren(QToolButton)} == {SIZE}
    finally:
        delete_window(window)
        application.setFont(original)
