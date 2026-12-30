"""Egenskaper kopiert mellom punkt, kurver og flater."""

from datetime import date

import pytest
from loose_data import FRAME, curve, document, point

from ardig.copying import copy_properties, copyable
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.form import form_surfaces
from ardig.rules import load_specification
from ardig.sosi import Document, SosiError

SPECIFICATION = load_specification("fkb-ar5")
DATES = "..DATAFANGSTDATO 20200601\n..VERIFISERINGSDATO 20210701\n..OPPHAV nibio\n"
CLASS = "..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n"
QUALITY = "..KVALITET\n...DATAFANGSTMETODE dig\n...NØYAKTIGHET 200\n...SYNBARHET 0\n"
SOURCE = point(3, 5000, 5000, extra=f'{CLASS}..INFORMASJON "sjekk i felt"\n{DATES}..REGISTRERINGSVERSJON "FKB 5.0"\n')


def copy(old, source, targets, *paths):
    return copy_properties(old, source, targets, paths, SPECIFICATION)


def rows(old, source, *targets):
    return {row.path: row for row in copyable(old, source, targets, SPECIFICATION)}


def test_from_point_to_curve():
    old = document(FRAME, curve(2, (0, 10000), (10000, 10000), extra="..ARAVGRTYPE 3000\n..OPPHAV samf\n"), SOURCE)
    new = copy(old, 3, [2], "DATAFANGSTDATO", "verifiseringsdato", "OPPHAV", "INFORMASJON")
    group = new.by_serial[2]
    assert [group.values(n) for n in ("DATAFANGSTDATO", "VERIFISERINGSDATO", "OPPHAV")] == [["20200601"], ["20210701"], ["nibio"]]
    assert '..INFORMASJON "sjekk i felt"\n' in group.text and group.values("ARAVGRTYPE") == ["3000"]
    assert group.coordinates == old.by_serial[2].coordinates and new.by_serial[3].text == old.by_serial[3].text
    assert old.by_serial[2].values("OPPHAV") == ["samf"]
    assert copy(new, 3, [2], "OPPHAV") is new


def test_from_curve_to_surface_and_back():
    line = curve(2, (0, 10000), (10000, 10000), extra=f"{QUALITY}{DATES}")
    formed = form_surfaces(document(FRAME, line, point(3, 5000, 5000, extra=CLASS), point(4, 5000, 15000, 30))).document
    surface = next(g for g in formed.groups if g.name == "FLATE" and g.values("ARTYPE") == ["21"]).serial
    new = copy(formed, 2, [surface], "OPPHAV", "DATAFANGSTDATO")
    assert new.by_serial[surface].values("OPPHAV") == ["nibio"] and new.by_serial[surface].values("REF")
    with pytest.raises(SosiError, match="KVALITET.SYNBARHET kan ikke kopieres.*finnes ikke på ArealressursFlate"):
        copy(formed, 2, [surface], "SYNBARHET")
    assert copy(new, surface, [1], "OPPHAV").by_serial[1].values("OPPHAV") == ["nibio"]


def test_whole_quality_is_inserted_on_another_curve():
    new = copy(document(FRAME, curve(2, (0, 1), (1, 1), extra=QUALITY)), 2, [1], "DATAFANGSTMETODE", "NØYAKTIGHET", "SYNBARHET")
    assert QUALITY in new.by_serial[1].text


def test_class_and_free_text_between_points():
    old = document(FRAME, point(3, 1, 1, extra=f"{CLASS}..STRENG \"EVE usikker\"\n"), point(4, 2, 2, 30), point(5, 3, 3, 60))
    new = copy(old, 3, [4, 5], "ARTYPE", "ARTRESLAG", "ARSKOGBON", "ARGRUNNF", "STRENG")
    body = old.by_serial[3].text.partition("\n")[2].partition("..NØ")[0]
    assert all(new.by_serial[serial].text.partition("\n")[2].partition("..NØ")[0] == body for serial in (4, 5))


def test_every_property_is_listed_with_what_the_target_has():
    old = document(FRAME, SOURCE.replace("..OBJTYPE", "..IDENT\n...LOKALID abc\n..OBJTYPE"), point(4, 2, 2, extra="..OPPHAV komm\n"))
    found = rows(old, 3, 4)
    assert list(found)[:3] == ["IDENT.LOKALID", "OBJTYPE", "ARTYPE"]
    assert found["IDENT.LOKALID"].obstacle == "gjelder bare denne gruppen" == found["OBJTYPE"].obstacle
    assert found["OPPHAV"].value == "nibio (NIBIO)" and found["OPPHAV"].now == ("komm (Kommune)",) and found["OPPHAV"].usual
    assert found["INFORMASJON"].now == ("",) and not found["INFORMASJON"].usual
    assert not found["REGISTRERINGSVERSJON"].obstacle and not found["REGISTRERINGSVERSJON"].usual
    assert rows(old, 3, 1)["ARTYPE"].obstacle == "finnes ikke på ArealressursGrense" == rows(old, 3, 4, 1)["ARTYPE"].obstacle


def test_fictitious_boundary_does_not_get_a_verification_date():
    old = document(FRAME, curve(2, (0, 1), (1, 1), kind="ArealressursGrenseFiktiv"), SOURCE)
    found = rows(old, 3, 2)
    assert found["VERIFISERINGSDATO"].obstacle and not found["DATAFANGSTDATO"].obstacle


def test_what_would_make_the_file_wrong_is_refused():
    short = curve(2, (0, 1), (1, 1), extra="..KVALITET 82 200 0\n")
    old = document(FRAME, short, curve(6, (0, 2), (1, 2), extra=QUALITY.replace("dig", "mdig")), curve(7, (0, 3), (1, 3)))
    assert "..KVALITET 82 200 0\n" in copy(old, 2, [7], "KVALITET").by_serial[7].text
    assert rows(old, 2, 6)["KVALITET"].obstacle == rows(old, 6, 2)["KVALITET.SYNBARHET"].obstacle != ""
    assert rows(old, 6, 7)["KVALITET.DATAFANGSTMETODE"].obstacle == "koden er ikke i kodelisten"
    for source, targets, name, text in ((2, [2], "KVALITET", "en annen"), (2, [9], "KVALITET", "9 finnes ikke"), (2, [7], "OPPHAV", "har ikke OPPHAV")):
        with pytest.raises(SosiError, match=text):
            copy(old, source, targets, name)


def test_what_the_specification_does_not_know_can_be_copied_to_any_group():
    old = document(FRAME, SOURCE)
    assert '..REGISTRERINGSVERSJON "FKB 5.0"' in copy(old, 3, [1], "REGISTRERINGSVERSJON").by_serial[1].text


def test_without_a_specification():
    old = Document(document(FRAME, SOURCE, point(4, 2, 2)).text.replace("\n", "\r\n"))
    new = copy_properties(old, 3, [4], ["OPPHAV"], None)
    assert "..OPPHAV nibio\r\n" in new.by_serial[4].text
    assert [row.path for row in copyable(old, 3, [1], None) if row.obstacle] == ["OBJTYPE"]


def test_the_tool_only_sets_what_is_copied():
    values = {"fra": 3, "til": [4], "egenskap": ["OPPHAV"]}
    old = document(FRAME, SOURCE, point(4, 2, 2, extra="..DATAFANGSTDATO 20100101\n"))
    result = run_tool(load_registry()[0], "kopier", old, values, SPECIFICATION, date(2020, 1, 1), {})
    assert result.document.by_serial[4].values("DATAFANGSTDATO") == ["20100101"]
