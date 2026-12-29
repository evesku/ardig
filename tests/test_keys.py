"""Hurtigtastene som står ved siden av funksjonene."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import Qt  # noqa: E402
from qgis.PyQt.QtWidgets import QToolButton  # noqa: E402

from ardig.gui.keys import KeyLine  # noqa: E402
from ardig.gui.quick_classes import class_codes  # noqa: E402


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
        assert shown > 15


def test_shown_keys_follow_what_the_user_chooses(window, application):
    key, line = button_key(window, window._split), window._quick.findChild(KeyLine)
    narrow = key.parentWidget().sizeHint().width()
    window.shortcuts.save(window.shortcuts.current() | {"del": "Ctrl+Shift+D", "hent_klasse": "", "gjenta_klasse": "F6"})
    application.processEvents()
    assert key.text() == "Ctrl+Shift+D" and key.parentWidget().sizeHint().width() > narrow
    assert key.parentWidget().rect().contains(key.geometry())
    fetch, repeat = (part[0] for part in line._parts)
    assert not fetch.isVisible() and repeat.isVisible() and repeat.text() == "F6"
    window.shortcuts.save(window.shortcuts.current() | {"del": "", "gjenta_klasse": ""})
    assert key.text() == "" and not line.isVisible()


def test_search_field_shows_the_key_until_it_is_used(window, application):
    window._panels.show_page(window._search)
    key = next(child for child in window._search.field.children() if child.objectName() == "key")
    assert key.isVisible() and key.text() == "Ctrl+F"
    window._search.field.setText("myr")
    assert not key.isVisible()
    make = next(child for child in window._search._main.children() if child.objectName() == "key")
    assert make.text() == "Ctrl+Enter"


@pytest.mark.parametrize(
    "values, expected",
    [(("21", "98", "98", "45"), "(21, 98, 98, 45)"), (("21", "98", "", "44"), "(21, 98, –, 44)"), (("21",), "(21, –, –, –)")],
)
def test_codes_show_what_is_missing(window, values, expected):
    assert class_codes(window._quick.rule, values) == expected


def test_buttons_without_text_keep_icons_on_one_line(window, application):
    window.resize(900, 700)
    application.processEvents()
    buttons = [button for button in window._button_keys if button.parentWidget() is window._bar and button.isVisible()]
    assert {button.toolButtonStyle() for button in buttons} == {Qt.ToolButtonStyle.ToolButtonIconOnly}
    assert len({button.height() for button in buttons}) == 1
