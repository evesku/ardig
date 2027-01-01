"""Knappene «Hjelp» og «Dokumentasjon», og vinduene de åpner."""

import pytest

pytest.importorskip("qgis.PyQt")

from qgis.PyQt.QtCore import Qt, QUrl  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402

from ardig.gui.guide.pages import DOCS, about, chapters  # noqa: E402


def test_the_buttons_are_at_the_bottom_of_the_module_bar(window):
    bar = window.module_bar
    assert list(bar.bottom) == ["Søk", "Hjelp", "Dokumentasjon"]
    lowest = max(button.geometry().bottom() for button in bar.buttons.values())
    assert all(button.isVisible() and button.geometry().top() > lowest for button in bar.bottom.values())
    assert all(bar.rect().contains(button.geometry()) for button in bar.bottom.values())


def test_every_tool_has_a_section_in_the_documentation(window):
    found = chapters()
    tools = [f.action.text() for f in window.functions if f.mode and not f.action.text().startswith("Plugin")]
    assert len(tools) > 10
    assert not [name for name in tools if not about(name, found)]


def test_help_tells_about_the_tool_in_use(window):
    window.editing.redraw.trigger()
    window.module_bar.bottom["Hjelp"].click()
    help_window = window.guide.window
    assert help_window.isVisible()
    assert help_window.page.toPlainText().startswith("Tegn om")
    assert window.editing.redraw.isChecked()  # Verktøyet er fortsatt på.

    help_window.more.click()
    assert window.guide.reader.current.name == "redigere.md"


def test_help_without_a_tool_shows_how_to_start(window):
    QTest.keyClick(window.canvas, Qt.Key.Key_F9)
    assert window.guide.window.page.toPlainText().startswith("Kom i gang")


def test_the_documentation_can_be_searched_and_followed(window):
    window.module_bar.bottom["Dokumentasjon"].click()
    reader = window.guide.reader
    assert reader.isVisible() and reader.current == DOCS / "brukerveiledning" / "kom-i-gang.md"
    assert len(reader.rows) == len(chapters()) > 10

    reader.find.setText("knutepunkt")
    shown = [path.name for path, row in reader.rows.items() if not row.isHidden()]
    assert "redigere.md" in shown and "kom-i-gang.md" in shown and "paneler.md" not in shown
    assert reader.page.extraSelections()

    reader.find.clear()
    reader.open_page(DOCS / "brukerveiledning" / "redigere.md")
    reader.page.anchorClicked.emit(QUrl("hurtigtaster.md"))
    assert reader.current.name == "hurtigtaster.md"


def test_documentation_that_is_missing_is_explained(tmp_path):
    assert chapters(tmp_path) == []
