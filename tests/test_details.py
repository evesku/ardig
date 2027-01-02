"""De påkrevde egenskapene utenom klassen."""

from datetime import date, timedelta

import pytest
from loose_data import FRAME, curve, document, point

from ardig.details import add_property, detail, edit_properties, other_properties, set_details, shown
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.rules import SpecError, load_specification, parse_specification
from ardig.sosi import Document, SosiError

SPECIFICATION = load_specification("fkb-ar5")
QUALITY = "..KVALITET\n...DATAFANGSTMETODE fot\n...NØYAKTIGHET 200\n"
LINE = curve(2, (0, 10000), (10000, 10000), extra=f"..ARAVGRTYPE 7200\n{QUALITY}..OPPHAV samf\n")


def change(old, serial, **values):
    return set_details(old, [serial], values, SPECIFICATION)


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_a_value_is_changed_and_a_missing_one_is_inserted_in_its_place(eol):
    old = Document(document(FRAME, LINE).text.replace("\n", eol))
    new = change(old, 2, ARAVGRTYPE="3000", SYNBARHET="0", VERIFISERINGSDATO="1.2.2020")
    expected = (
        "..ARAVGRTYPE 3000\n..KVALITET\n...DATAFANGSTMETODE fot\n...NØYAKTIGHET 200\n...SYNBARHET 0\n"
        "..VERIFISERINGSDATO 20200201\n..OPPHAV samf\n..NØ\n"
    )
    assert expected.replace("\n", eol) in new.text
    assert Document(new.text).text == new.text and new.by_serial[1] == old.by_serial[1]
    assert change(new, 2, SYNBARHET="0") is new


def test_everything_can_be_added_to_a_bare_boundary():
    values = {"ARAVGRTYPE": "4206", "DATAFANGSTMETODE": "dig", "NØYAKTIGHET": "200", "SYNBARHET": "0"}
    new = change(document(FRAME), 1, **values)
    assert "Grense\n..ARAVGRTYPE 4206\n..KVALITET\n...DATAFANGSTMETODE dig\n...NØYAKTIGHET 200\n...SYNBARHET 0\n..NØ" in new.text


def test_a_point_without_a_surface_has_the_same_properties_as_a_surface():
    new = change(document(FRAME, point(3, 5, 5)), 3, KLASSIFISERINGSMETODE="sOrto", OPPHAV="nibio")
    assert "..ARTYPE 21\n..KLASSIFISERINGSMETODE sOrto\n..OPPHAV nibio\n..NØ" in new.text


@pytest.mark.parametrize(
    "name, value, message",
    [
        ("ARAVGRTYPE", "1", "ARAVGRTYPE kan ikke være 1"),
        ("NØYAKTIGHET", "2,5", "helt tall over 0"),
        ("OPPHAV", " ", "påkrevd og kan ikke være tom"),
        ("DATAFANGSTDATO", "31.02.2020", "må være en dato"),
        ("DATAFANGSTDATO", f"{date.today() + timedelta(2):%d.%m.%Y}", "frem i tid"),
        ("KLASSIFISERINGSMETODE", "sOrto", "kan ikke settes på .KURVE 2"),
        ("IDENT", "1", "kan ikke settes på"),
    ],
)
def test_wrong_values_are_rejected(name, value, message):
    with pytest.raises(SosiError, match=message):
        change(document(FRAME, LINE), 2, **{name: value})


def test_fictive_boundary_has_no_verification_date():
    old = document(FRAME, curve(2, (0, 1), (5, 5), kind="ArealressursGrenseFiktiv"))
    with pytest.raises(SosiError, match="kan ikke settes på"):
        change(old, 2, VERIFISERINGSDATO="20200101")
    assert detail(change(old, 2, DATAFANGSTDATO="20200101").by_serial[2], "DATAFANGSTDATO") == "20200101"


def test_quality_on_one_line_and_on_single_points():
    old = document(FRAME, curve(2, (0, 1), (5, 5), extra="..KVALITET 24 200\n"))
    with pytest.raises(SosiError, match="KVALITET på én linje"):
        change(old, 2, SYNBARHET="0")
    text = document(FRAME, LINE).text.replace("10000 10000\n.SLUTT", "10000 10000\n..KVALITET\n...SYNBARHET 3\n.SLUTT")
    assert detail(Document(text).by_serial[2], "KVALITET.SYNBARHET") == ""


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_information_is_optional_and_removed_when_empty(eol):
    old = Document(document(FRAME, LINE, point(3, 5, 5)).text.replace("\n", eol))
    for serial in (2, 3):
        new = change(old, serial, INFORMASJON=" sjekk i felt ")
        assert f'..INFORMASJON "sjekk i felt"{eol}..NØ' in new.text
        assert detail(Document(new.text).by_serial[serial], "INFORMASJON") == "sjekk i felt"
        assert change(new, serial, INFORMASJON="").text == old.text
    assert change(old, 2, INFORMASJON="") is old
    with pytest.raises(SosiError, match="høyst 255 tegn, og har 256"):
        change(old, 2, INFORMASJON="x" * 256)


def test_information_without_quotes_keeps_its_spaces():
    old = document(FRAME, point(3, 5, 5, extra="..INFORMASJON to  ord ! merknad\n"))
    assert detail(old.by_serial[3], "INFORMASJON") == "to  ord"
    assert "..ARTYPE 21\n ! merknad\n..NØ" in change(old, 3, INFORMASJON="").text


def test_dates_are_shown_as_they_are_written():
    assert shown("dato", "20181023") == "23.10.2018" == shown("dato", "20181023120000")
    assert shown("dato", "ukjent") == "ukjent"


def test_only_the_chosen_property_is_changed_by_the_tool():
    old = document(FRAME, LINE)
    values = {"objekt": [2], "sett": ["ARAVGRTYPE=3000"]}
    result = run_tool(load_registry()[0], "påkrevd", old, values, SPECIFICATION, date(2020, 1, 1), {"OPPHAV": "nibio"})
    assert result.document.by_serial[2].values("OPPHAV") == ["samf"]


@pytest.mark.parametrize("value", ["[A]", "{X: A}", "{X: [A, B.A]}", "{X: [A.B.C]}"])
def test_specification_is_checked(value):
    text = "navn: T\nversjon: 1\nregler:\n  - {id: R, type: lovlige_kombinasjoner, objekttype: X, egenskaper: [A], lovlige: [[1]]}\n"
    with pytest.raises(SpecError, match="paakrevd"):
        parse_specification(f"{text}paakrevd: {value}\n")


def test_nothing_in_the_file_is_left_out():
    extra = (
        "..IDENT\n...LOKALID a-1\n...NAVNEROM b\n..LTEMA 4011\n..OPPHAV jm\n..INFORMASJON en\n..INFORMASJON to\n"
        "..SYNBARHET 0\n..KVALITET dig 200\n..NOE\n"
    )
    group = document(FRAME, curve(2, (0, 10000), (10000, 10000), extra=extra)).by_serial[2]
    found = other_properties(group, ["OPPHAV", "INFORMASJON", "OBJTYPE"])
    assert found == {
        "IDENT.LOKALID": "a-1",
        "IDENT.NAVNEROM": "b",
        "LTEMA": "4011",
        "INFORMASJON": "en",  # menyen kan ikke vise en som står flere ganger
        "INFORMASJON#2": "to",
        "SYNBARHET": "0",
        "KVALITET": "dig 200",
        "NOE": "",
    }
    assert other_properties(group, [])["OPPHAV"] == "jm"


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_everything_in_the_file_can_be_edited(eol):
    extra = (
        "..IDENT\n...LOKALID a-1\n..INFORMASJON en\n..INFORMASJON to ! merknad\n..KVALITET dig 200\n..NOE\n"
    )
    old = Document(document(FRAME, curve(2, (0, 10000), (10000, 10000), extra=extra)).text.replace("\n", eol))

    def edited(**values):
        new = edit_properties(old, [2], {name.replace("__", "#").replace("_", "."): text for name, text in values.items()})
        assert Document(new.text).text == new.text and new.by_serial[1] == old.by_serial[1]
        assert new.by_serial[2].coordinates == old.by_serial[2].coordinates
        return new.by_serial[2].text.replace("\r\n", "\n")

    before = old.by_serial[2].text.replace("\r\n", "\n")
    assert edited(OBJTYPE="KantUtsnitt") == before.replace("ArealressursGrense", "KantUtsnitt")
    assert edited(IDENT_LOKALID="b 2") == before.replace("a-1", '"b 2"')
    assert edited(INFORMASJON__2="tre") == before.replace("to !", "tre !")
    assert edited(KVALITET="fot 10 0") == before.replace("dig 200", "fot 10 0")
    assert edited(NOE="x") == before.replace("..NOE", "..NOE x")
    assert edited(INFORMASJON="") == before.replace("..INFORMASJON en\n", "")
    assert edited(IDENT_LOKALID="") == before.replace("..IDENT\n...LOKALID a-1\n", "")
    assert edit_properties(old, [2], {"KVALITET": "dig 200"}) is old
    for values, problem in (({"OBJTYPE": " "}, "kan ikke være tom"), ({"REF": "1"}, "Ingen av"), ({"NØ": "1"}, "Ingen av")):
        with pytest.raises(SosiError, match=problem):
            edit_properties(old, [2], values)
    with pytest.raises(SosiError, match="linjeskift"):
        edit_properties(old, [2], {"NOE": "a\n.SLUTT"})


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_a_property_with_any_name_can_be_added(eol):
    old = Document(document(FRAME, LINE, point(3, 5, 5)).text.replace("\n", eol))
    new = add_property(old, [2, 3], "..min-egen", "to ord")
    for serial in (2, 3):
        assert f'..MIN-EGEN "to ord"{eol}..NØ' in new.by_serial[serial].text
        assert new.by_serial[serial].coordinates == old.by_serial[serial].coordinates
    assert Document(new.text).text == new.text and new.by_serial[1] == old.by_serial[1]
    under = add_property(old, [2], "KVALITET.SYNBARHET", "1")
    assert f"...NØYAKTIGHET 200{eol}...SYNBARHET 1{eol}..OPPHAV" in under.text
    assert f"..IDENT{eol}...LOKALID a{eol}..NØ" in add_property(old, [2], "IDENT.LOKALID", "a").text
    for name, value, problem in (
        ("", "1", "Skriv navnet"),
        ("A", " ", "Skriv en verdi"),
        ("to ord", "1", "kan ikke være navn"),
        ("A.B.C", "1", "kan ikke være navn"),
        ("nø", "1", "geometrien"),
        ("REF", "1", "geometrien"),
        ("opphav", "1", "finnes fra før"),
        ("A", "a\n.SLUTT", "linjeskift"),
    ):
        with pytest.raises(SosiError, match=problem):
            add_property(old, [2], name, value)
