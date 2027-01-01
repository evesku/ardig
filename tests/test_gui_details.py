"""De påkrevde egenskapene i menyen for det som er valgt."""

import pytest

pytest.importorskip("qgis.gui")

from qgis.core import QgsApplication  # noqa: E402
from qgis.PyQt.QtCore import QDate, QPoint, Qt  # noqa: E402
from qgis.PyQt.QtTest import QTest  # noqa: E402
from test_gui import click, message, only_areas, shown  # noqa: E402, F401
from test_gui_loose import loose  # noqa: E402, F401
from ardig.gui.theme import DARK, LIGHT, stylesheet  # noqa: E402
from ardig.sosi import Document  # noqa: E402

FIELD, FOREST, LINE = (6600050, 100030), (6600020, 100180), (6600050, 100200)


@pytest.fixture
def opened(window, only_areas):  # noqa: F811
    assert window.open(only_areas)
    window.activateWindow()
    QTest.qWait(20)
    return window


def field(window, name):
    surface = window.editing.surface
    return (surface.details.fields | surface.optional.details.fields)[name]


def pick(window, name, text):
    choice = field(window, name)
    index = choice.findText(f" ({text})", Qt.MatchFlag.MatchEndsWith)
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
    return window.workspace.session.document.by_serial[serial].values(name)


def test_surface_properties_are_in_the_same_menu(opened):
    click(opened, *FIELD)
    details = opened.editing.surface.details
    assert details.isVisible() and opened.editing.surface.editor.isVisible()
    assert list(details.fields) == ["KLASSIFISERINGSMETODE", "DATAFANGSTDATO", "VERIFISERINGSDATO", "OPPHAV"]
    assert field(opened, "OPPHAV").placeholderText() == "Mangler" == field(opened, "DATAFANGSTDATO").placeholderText()
    pick(opened, "OPPHAV", "NIBIO")
    write(opened, "DATAFANGSTDATO", "1.6.2020")
    assert values(opened, 5, "OPPHAV") == ["nibio"] and values(opened, 5, "DATAFANGSTDATO") == ["20200601"]
    assert field(opened, "DATAFANGSTDATO").text() == "01.06.2020" and opened.canvas.hasFocus()
    assert message(opened) == "Flate 5 er endret: Datafangstdato 1.6.2020"
    opened.editing.undo()
    assert field(opened, "DATAFANGSTDATO").text() == "" and field(opened, "OPPHAV").currentText() == "nibio (NIBIO)"


def test_a_photo_date_does_not_change_the_other_properties(opened):
    click(opened, *FIELD)
    write(opened, "VERIFISERINGSDATO", "1.6.2020")
    opened.editing.registration.use.setChecked(True)
    opened.editing.registration.edit.setDate(QDate(2021, 1, 1))
    pick(opened, "OPPHAV", "NIBIO")
    assert values(opened, 5, "VERIFISERINGSDATO") == ["20200601"]


def test_wrong_date_is_not_written(opened):
    click(opened, *FIELD)
    write(opened, "DATAFANGSTDATO", "i går")
    assert message(opened) == "Ikke endret. DATAFANGSTDATO må være en dato, som 31.12.2026"
    assert field(opened, "DATAFANGSTDATO").text() == "" and not opened.workspace.session.can_undo


def test_several_surfaces_are_changed_in_one_step(opened):
    click(opened, *FIELD)
    pick(opened, "OPPHAV", "NIBIO")
    click(opened, *FOREST, Qt.KeyboardModifier.ControlModifier)
    assert field(opened, "OPPHAV").placeholderText() == "Mangler på noen" and field(opened, "OPPHAV").missing
    pick(opened, "OPPHAV", "Kommune")
    assert values(opened, 5, "OPPHAV") == values(opened, 6, "OPPHAV") == ["komm"]
    assert message(opened) == "2 flater er endret: Opphav komm (Kommune)"
    opened.editing.undo()
    assert values(opened, 5, "OPPHAV") == ["nibio"] and values(opened, 6, "OPPHAV") == []


def test_boundary_of_a_surface_is_chosen_by_clicking_on_the_line(opened):
    click(opened, *LINE)
    assert opened.workspace.curve == 3 and not opened.workspace.chosen and "Grense 3" in shown(opened)
    assert not opened.editing.surface.editor.isVisible() and len(opened.editing.surface.details.fields) == 7
    pick(opened, "ARAVGRTYPE", "Vanngrense")
    pick(opened, "KVALITET.SYNBARHET", "Fullt ut synlig")
    write(opened, "KVALITET.NØYAKTIGHET", "200", None)
    click(opened, *FIELD)  # Det som er skrevet hører til grensen.
    assert values(opened, 3, "ARAVGRTYPE") == ["3000"] and values(opened, 3, "SYNBARHET") == ["0"]
    assert values(opened, 3, "NØYAKTIGHET") == ["200"] and opened.workspace.curve is None
    assert "Flate 5" in shown(opened) and len(opened.editing.surface.details.fields) == 4
    QTest.keyClick(opened.canvas, Qt.Key.Key_Escape)
    assert not opened.editing.surface.details.isVisible()


def test_point_and_loose_boundary(loose):  # noqa: F811
    click(loose, 6600050, 100050)
    pick(loose, "KLASSIFISERINGSMETODE", "Ortofoto, sikker")
    assert values(loose, 3, "KLASSIFISERINGSMETODE") == ["sOrto"] and message(loose).startswith("Punkt 3 er endret")
    click(loose, 6600080, 100100)
    assert loose.workspace.curve == 2 and "3000 (Vanngrense)" in shown(loose)
    pick(loose, "ARAVGRTYPE", "Samferdselsgrense")
    assert "7200 (Samferdselsgrense)" in shown(loose) and loose.workspace.curve == 2


def test_boundary_in_the_worklist_shows_its_properties(opened):
    opened.workflow.search.field.setText("mangler opphav")
    opened.workflow.search.search()
    assert "grenser" in {record.kind for record in opened.workflow.search.hits.records}
    opened.workflow.make_list.trigger()
    for _ in range(8):
        if opened.workspace.curve is not None:
            break
        opened.workflow.forward.trigger()
    assert opened.workspace.curve is not None and opened.editing.surface.details.isVisible()
    assert len(opened.editing.surface.details.fields) == 7


def test_information_is_only_on_the_objects_the_user_has_written_it_on(opened, tmp_path):
    count = opened.workspace.session.document.text.count("INFORMASJON")
    click(opened, *FOREST)
    box = field(opened, "INFORMASJON")
    assert box.isVisible() and box.placeholderText() == "Valgfri" and opened.editing.surface.text.isVisible()
    QTest.keyClick(box, Qt.Key.Key_Return)  # Uten tekst blir ingenting skrevet.
    pick(opened, "OPPHAV", "NIBIO")
    assert opened.workspace.session.document.text.count("INFORMASJON") == count

    write(opened, "INFORMASJON", "sjekk i felt")
    assert message(opened) == "Flate 6 er endret: Informasjon sjekk i felt"
    click(opened, *LINE)
    QTest.qWait(20)
    assert field(opened, "INFORMASJON").isVisible()
    write(opened, "INFORMASJON", "bekk")
    assert opened.files.save_to(tmp_path / "med.sos")
    saved = Document.read(tmp_path / "med.sos")
    assert saved.text.count("INFORMASJON") == count + 2
    assert saved.by_serial[6].values("INFORMASJON") == ['"sjekk i felt"'] and saved.by_serial[6].values("STRENG") == []
    assert saved.by_serial[3].values("INFORMASJON") == ["bekk"]

    click(opened, *FOREST)
    write(opened, "INFORMASJON", "", None)
    QTest.keyClick(field(opened, "INFORMASJON"), Qt.Key.Key_Backspace)
    QTest.keyClick(field(opened, "INFORMASJON"), Qt.Key.Key_Return)
    assert message(opened) == "Flate 6 er endret: Informasjon er fjernet" and field(opened, "INFORMASJON").isVisible()
    assert "INFORMASJON" not in opened.workspace.session.document.by_serial[6].text


def red(widget):
    """Om det er tegnet rød ramme langs kanten av feltet."""
    image = widget.grab().toImage()
    ratio = widget.devicePixelRatioF()
    color = image.pixelColor(int(widget.width() * ratio / 2), int(ratio))
    return color.red() > 180 and color.green() < 120 and color.blue() < 120


@pytest.mark.parametrize("mode", ["lys", "mørk"])
def test_only_required_fields_without_a_value_are_red(opened, mode):
    app = QgsApplication.instance()
    before = app.styleSheet()
    app.setStyleSheet(stylesheet({"lys": LIGHT, "mørk": DARK}[mode]))
    try:
        click(opened, *FIELD)
        details, optional = opened.editing.surface.details, opened.editing.surface.optional
        assert all(red(box) for box in details.fields.values())
        assert not any(red(box) for box in opened.editing.surface.editor.choices.values())
        pick(opened, "OPPHAV", "NIBIO")
        write(opened, "DATAFANGSTDATO", "1.6.2020")
        assert [name for name, box in details.fields.items() if red(box)] == ["KLASSIFISERINGSMETODE", "VERIFISERINGSDATO"]
        assert optional.text.isVisible() and optional.text.text() == ""
        assert not red(optional.text) and not red(field(opened, "INFORMASJON"))
    finally:
        app.setStyleSheet(before)


def test_optional_properties_have_a_heading_below_the_required(opened):
    click(opened, *FIELD)
    surface = opened.editing.surface
    required = max(box.mapTo(surface, QPoint(0, 0)).y() for box in surface.details.fields.values())
    heading = surface.optional._heading
    assert heading.isVisible() and heading.text() == "Valgfritt"
    assert required < heading.mapTo(surface, QPoint(0, 0)).y() < surface.text.mapTo(surface, QPoint(0, 0)).y()
    click(opened, *LINE)
    assert heading.isVisible() and surface.text.isVisible()
    QTest.keyClick(opened.canvas, Qt.Key.Key_Escape)
    assert not heading.isVisible()


def test_class_that_is_missing_can_be_filled_in(window):
    click(window, *FIELD)
    choices = window.editing.surface.editor.choices
    assert choices["ARTYPE"].currentText() == "21 (Fulldyrka jord)" and not red(choices["ARTYPE"])
    assert all(red(choices[name]) for name in ("ARTRESLAG", "ARSKOGBON", "ARGRUNNF"))
    assert choices["ARTRESLAG"].placeholderText() == "Mangler"
    choice = choices["ARTRESLAG"]
    choice.setCurrentIndex(0)
    choice.activated.emit(0)
    assert not window.workspace.session.can_undo and red(choices["ARGRUNNF"])  # Grunnforhold må velges.
    choice = choices["ARGRUNNF"]
    choice.setCurrentIndex(choice.findData("44"))
    choice.activated.emit(choice.currentIndex())
    assert "..ARTYPE 21\n..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n" in window.workspace.session.document.by_serial[5].text
    assert not any(red(box) for box in choices.values())
    window.editing.undo()
    assert values(window, 5, "ARTRESLAG") == [] and red(choices["ARTRESLAG"])


def test_the_rest_of_the_file_is_edited_under_the_menu(window, only_areas):  # noqa: F811
    text = only_areas.read_text(encoding="utf-8")
    only_areas.write_text(text.replace("..ARTYPE 21\n", "..LTEMA 4011\n..SYNBARHET 0\n..ARTYPE 21\n", 1), encoding="utf-8")
    assert window.open(only_areas)
    window.activateWindow()
    others = window.editing.surface.others

    def put(name, text):
        others.fields[name].setFocus()
        others.fields[name].selectAll()
        QTest.keyClick(others.fields[name], Qt.Key.Key_Delete)
        QTest.keyClicks(others.fields[name], text)
        QTest.keyClick(others.fields[name], Qt.Key.Key_Return)

    click(window, *FIELD)
    assert others.isVisible() and list(others.fields) == ["OBJTYPE", "LTEMA", "SYNBARHET"]
    assert others._heading.text() == "Andre egenskaper i .FLATE 5"
    assert others.fields["SYNBARHET"].currentText() == "0 (Fullt ut synlig)"
    put("LTEMA", "4012")
    assert values(window, 5, "LTEMA") == ["4012"] and message(window) == "Flate 5 er endret: Ltema 4012"
    window.editing.undo()
    assert values(window, 5, "LTEMA") == ["4011"] and others.fields["LTEMA"].text() == "4011"

    click(window, *FOREST, Qt.KeyboardModifier.ControlModifier)
    assert others.fields["LTEMA"].placeholderText() == "Mangler på noen"
    put("LTEMA", "")  # tømmer ikke noe når verdiene er ulike
    assert values(window, 5, "LTEMA") == ["4011"]
    put("LTEMA", "4013")
    assert values(window, 5, "LTEMA") == ["4013"] and message(window) == "Flate 5 er endret: Ltema 4013"

    click(window, *FIELD)
    put("LTEMA", "")
    assert "LTEMA" not in others.fields and values(window, 5, "LTEMA") == []
    put("OBJTYPE", "Annet")
    assert values(window, 5, "OBJTYPE") == ["Annet"] and "har ingen regler for Annet" in message(window)
    assert {"ARTYPE", "ARGRUNNF"} <= others.fields.keys()  # fortsatt med når reglene ikke gjelder

    click(window, *LINE)
    assert others.isVisible() and "OBJTYPE" in others.fields
    QTest.keyClick(window.canvas, Qt.Key.Key_Escape)
    assert not others.isVisible()


def add(window, name, value):
    new = window.editing.surface.others.new
    new.name.setFocus()
    QTest.keyClicks(new.name, name)
    QTest.keyClick(new.name, Qt.Key.Key_Return)
    assert new.value.hasFocus()
    QTest.keyClicks(new.value, value)
    QTest.keyClick(new.value, Qt.Key.Key_Return)


def test_properties_with_any_name_can_be_added(opened):
    others = opened.editing.surface.others
    click(opened, *LINE)
    add(opened, "min_egen", "verdi 1")
    assert values(opened, 3, "MIN_EGEN") == ['"verdi 1"'] and others.fields["MIN_EGEN"].text() == "verdi 1"
    assert message(opened) == "Grense 3 har fått egenskapen MIN_EGEN verdi 1"
    assert others.new.name.text() == "" == others.new.value.text() and opened.canvas.hasFocus()
    add(opened, "min_egen", "2")
    assert "finnes fra før" in message(opened) and others.new.value.text() == "2"
    QTest.keyClick(others.new.value, Qt.Key.Key_Escape)
    assert others.new.name.text() == ""

    click(opened, *FIELD)
    add(opened, "EN", "1")
    click(opened, *FOREST, Qt.KeyboardModifier.ControlModifier)
    add(opened, "EN", "2")  # bare den som mangler den
    assert values(opened, 5, "EN") == ["1"] and values(opened, 6, "EN") == ["2"]
    assert message(opened) == "Flate 6 har fått egenskapen EN 2"
    opened.editing.undo()
    assert values(opened, 6, "EN") == []

    others.new.name.setText("TO")
    others.new.value.setText("x")
    click(opened, *LINE)  # det som er skrevet, går ikke tapt
    assert values(opened, 5, "TO") == ["x"] == values(opened, 6, "TO") and values(opened, 3, "TO") == []
    assert others.new.name.text() == ""


def test_a_boundary_can_have_a_text(opened):
    QTest.keyClicks(opened.editing.registration.initials, "eve")
    click(opened, *LINE)
    QTest.keyClick(opened.canvas, Qt.Key.Key_K)
    assert opened.editing.surface.text.hasFocus()
    QTest.keyClicks(opened.editing.surface.text, "sjekk")
    QTest.keyClick(opened.editing.surface.text, Qt.Key.Key_Return)
    assert values(opened, 3, "STRENG") == ['"EVE sjekk"'] and message(opened) == "Streng på grense 3: EVE sjekk"
    assert "STRENG" not in opened.editing.surface.others.fields
