"""De påkrevde egenskapene i menyen for det som er valgt."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.PyQt.QtCore import QDate, Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import click, message, only_areas, shown  # noqa: E402, F401
from test_gui_loose import loose  # noqa: E402, F401

FIELD, FOREST, LINE = (6600050, 100030), (6600020, 100180), (6600050, 100200)


@pytest.fixture
def opened(window, only_areas):  # noqa: F811
    assert window.open(only_areas)
    window.activateWindow()
    QTest.qWait(20)
    return window


def field(window, name):
    return window._surface.details.fields[name]


def pick(window, name, text):
    choice = field(window, name)
    index = choice.findText(f"{text} (", Qt.MatchFlag.MatchStartsWith)
    assert index >= 0
    choice.setCurrentIndex(index)
    choice.activated.emit(index)


def write(window, name, text, end=Qt.Key.Key_Return):
    field(window, name).setFocus()
    field(window, name).selectAll()
    QTest.keyClicks(field(window, name), text)
    if end:
        QTest.keyClick(field(window, name), end)


def values(window, serial, name):
    return window.session.document.by_serial[serial].values(name)


def test_surface_properties_are_in_the_same_menu(opened):
    click(opened, *FIELD)
    details = opened._surface.details
    assert details.isVisible() and opened._surface.editor.isVisible()
    assert list(details.fields) == ["KLASSIFISERINGSMETODE", "DATAFANGSTDATO", "VERIFISERINGSDATO", "OPPHAV"]
    assert field(opened, "OPPHAV").placeholderText() == "Mangler" == field(opened, "DATAFANGSTDATO").placeholderText()
    pick(opened, "OPPHAV", "NIBIO")
    write(opened, "DATAFANGSTDATO", "1.6.2020")
    assert values(opened, 5, "OPPHAV") == ["nibio"] and values(opened, 5, "DATAFANGSTDATO") == ["20200601"]
    assert field(opened, "DATAFANGSTDATO").text() == "01.06.2020" and opened.canvas.hasFocus()
    assert message(opened) == "Flate 5 er endret: Datafangstdato 1.6.2020"
    opened.undo()
    assert field(opened, "DATAFANGSTDATO").text() == "" and field(opened, "OPPHAV").currentText() == "NIBIO (nibio)"


def test_a_photo_date_does_not_change_the_other_properties(opened):
    click(opened, *FIELD)
    write(opened, "VERIFISERINGSDATO", "1.6.2020")
    opened._registration.use.setChecked(True)
    opened._registration.edit.setDate(QDate(2021, 1, 1))
    pick(opened, "OPPHAV", "NIBIO")
    assert values(opened, 5, "VERIFISERINGSDATO") == ["20200601"]


def test_wrong_date_is_not_written(opened):
    click(opened, *FIELD)
    write(opened, "DATAFANGSTDATO", "i går")
    assert message(opened) == "Ikke endret. DATAFANGSTDATO må være en dato, som 31.12.2026"
    assert field(opened, "DATAFANGSTDATO").text() == "" and not opened.session.can_undo


def test_several_surfaces_are_changed_in_one_step(opened):
    click(opened, *FIELD)
    pick(opened, "OPPHAV", "NIBIO")
    click(opened, *FOREST, Qt.KeyboardModifier.ShiftModifier)
    assert field(opened, "OPPHAV").placeholderText() == "Flere verdier"
    pick(opened, "OPPHAV", "Kommune")
    assert values(opened, 5, "OPPHAV") == values(opened, 6, "OPPHAV") == ["komm"]
    assert message(opened) == "2 flater er endret: Opphav Kommune"
    opened.undo()
    assert values(opened, 5, "OPPHAV") == ["nibio"] and values(opened, 6, "OPPHAV") == []


def test_boundary_of_a_surface_is_chosen_by_clicking_on_the_line(opened):
    click(opened, *LINE)
    assert opened._curve == 3 and not opened._chosen and "Grense 3" in shown(opened)
    assert not opened._surface.editor.isVisible() and len(opened._surface.details.fields) == 7
    pick(opened, "ARAVGRTYPE", "Vanngrense")
    pick(opened, "KVALITET.SYNBARHET", "Fullt ut synlig")
    write(opened, "KVALITET.NØYAKTIGHET", "200", None)
    click(opened, *FIELD)  # Det som er skrevet hører til grensen.
    assert values(opened, 3, "ARAVGRTYPE") == ["3000"] and values(opened, 3, "SYNBARHET") == ["0"]
    assert values(opened, 3, "NØYAKTIGHET") == ["200"] and opened._curve is None
    assert "Flate 5" in shown(opened) and len(opened._surface.details.fields) == 4
    QTest.keyClick(opened.canvas, Qt.Key.Key_Escape)
    assert not opened._surface.details.isVisible()


def test_point_and_loose_boundary(loose):  # noqa: F811
    click(loose, 6600050, 100050)
    pick(loose, "KLASSIFISERINGSMETODE", "Ortofoto, sikker")
    assert values(loose, 3, "KLASSIFISERINGSMETODE") == ["sOrto"] and message(loose).startswith("Punkt 3 er endret")
    click(loose, 6600080, 100100)
    assert loose._curve == 2 and "Vanngrense" in shown(loose)
    pick(loose, "ARAVGRTYPE", "Samferdselsgrense")
    assert "Samferdselsgrense" in shown(loose) and loose._curve == 2


def test_boundary_in_the_worklist_shows_its_properties(opened):
    opened._search.field.setText("mangler opphav")
    opened._search.search()
    assert "grenser" in {record.kind for record in opened._search.hits.records}
    opened._make_list.trigger()
    for _ in range(8):
        if opened._curve is not None:
            break
        opened._forward.trigger()
    assert opened._curve is not None and opened._surface.details.isVisible()
    assert len(opened._surface.details.fields) == 7
