"""Fritekst på flatene, til kontrollen."""

from dataclasses import replace
from importlib.resources import files

import pytest
from conftest import FILE
from loose_data import FRAME, document, point

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.fysak import point_notes
from ardig.properties import free_text, set_free_text, with_initials
from ardig.rules import SpecError, load_specification, parse_specification
from ardig.sosi import Document, SosiError

SPECIFICATION = load_specification("fkb-ar5")
DEFINITION = SPECIFICATION.free_text
CLASS = "..ARTRESLAG 98\n..ARSKOGBON 98\n..ARGRUNNF 44\n"


def write(document, text, serial=3):
    return set_free_text(document, [serial], DEFINITION, text)


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_text_is_added_changed_and_removed(eol):
    original = Document(document(FRAME, point(3, 5, 5, extra=CLASS + "..OPPHAV nibio\n")).text.replace("\n", eol))
    new = write(original, " EVE usikker  grense ")
    row = f'..ARGRUNNF 44{eol}..STRENG "EVE usikker  grense"{eol}..OPPHAV nibio{eol}'
    assert row in new.text and free_text(new.by_serial[3], "STRENG") == "EVE usikker  grense"
    assert Document(new.text).text == new.text
    changed = write(new, 'sier "ja"')
    assert free_text(Document(changed.text).by_serial[3], "STRENG") == 'sier "ja"'
    assert write(changed, "").text == original.text
    assert write(original, "") is original and write(new, "EVE usikker  grense") is new


def test_text_without_quotes_and_comments_are_handled():
    old = document(FRAME, point(3, 5, 5, extra="..STRENG to ord ! merknad\n"))
    assert free_text(old.by_serial[3], "STRENG") == "to ord"
    assert "..STRENG ny ! merknad\n..NØ" in write(old, "ny").text
    assert "! merknad\n..NØ" in write(old, "").text and "STRENG" not in write(old, "").text
    empty = document(FRAME, point(3, 5, 5, extra="..STRENG\n"))
    assert "..STRENG ny\n..NØ" in write(empty, "ny").text


def test_text_is_placed_before_the_references_without_the_class():
    new = write(Document.read(FILE), "ny", 6)
    assert "..STRENG ny\n..REF :3" in new.text


def test_text_is_refused_where_it_does_not_belong():
    original = document(FRAME, point(3, 5, 5))
    assert "..STRENG tekst\n..NØ" in write(original, "tekst", 1).by_serial[1].text  # også på en kurve
    with pytest.raises(SosiError, match="Bare ArealressursFlate"):
        set_free_text(original, [1], replace(DEFINITION, object_type="ArealressursFlate"), "tekst")
    with pytest.raises(SosiError, match="finnes ikke"):
        write(original, "tekst", 99)
    with pytest.raises(SosiError, match="linjeskift"):
        write(original, "to\nlinjer")
    latin = Document(original.text.replace("UTF-8", "ISO8859-1"), "iso8859-1")
    with pytest.raises(SosiError, match="tegnsettet"):
        write(latin, "lang – strek")
    with pytest.raises(SosiError, match="flere ganger"):
        write(document(FRAME, point(3, 5, 5, extra="..STRENG a\n..STRENG b\n")), "c")


@pytest.mark.parametrize(
    "text, initials, old, expected",
    [
        ("sjekk", "EVE", "", "EVE sjekk"),
        ("EVE sjekk", "EVE", "", "EVE sjekk"),
        ("sjekk", "", "", "sjekk"),
        ("  ", "EVE", "EVE sjekk", ""),
        ("EVE ", "EVE", "EVE sjekk", ""),
        ("OBS sjekk", "EVE", "", "EVE OBS sjekk"),
        ("ABC rettet", "EVE", "ABC sjekk", "ABC rettet"),
        ("ny tekst", "EVE", "ABC sjekk", "EVE ny tekst"),
    ],
)
def test_initials_are_put_in_front_once(text, initials, old, expected):
    assert with_initials(text, initials, old) == expected


def tool(name, document, values, **more):
    return run_tool(load_registry()[0], name, document, values, SPECIFICATION, **more)


def test_the_text_does_not_count_as_a_new_registration():
    original = document(FRAME, point(3, 5, 5, extra=CLASS + "..OPPHAV komm\n"))
    result = tool("streng", original, {"objekt": [3], "tekst": "sjekk"}, registration={"OPPHAV": "nibio"})
    assert result.document.by_serial[3].values("OPPHAV") == ["komm"]
    with pytest.raises(SosiError, match="spesifikasjon"):
        run_tool(load_registry()[0], "streng", original, {"objekt": [3], "tekst": "sjekk"})


def test_a_new_surface_inside_does_not_take_the_text():
    original = write(Document.read(FILE), "sjekk", 5)
    line = [6600020, 100020, 6600040, 100020, 6600040, 100040, 6600020, 100040]
    new = tool("ny-flate", original, {"linje": line}).document
    texts = {g.serial: free_text(g, "STRENG") for g in new.groups if g.name == "FLATE"}
    assert len(texts) == 4 and [serial for serial, text in texts.items() if text] == [5]


def test_the_parts_of_a_surface_keep_the_text_and_a_merge_tells_what_is_lost():
    original = write(Document.read(FILE), "sjekk", 5)
    split = tool("del", original, {"flate": 5, "linje": [6600050, 99990, 6600050, 100110]}).document
    texts = [free_text(g, "STRENG") for g in split.groups if g.name == "FLATE"]
    assert texts.count("sjekk") == 2
    merged = tool("slå-sammen", original, {"flate": 6, "med": 5})
    assert merged.messages[-1] == "STRENG på flaten som ble fjernet: «sjekk»"


def test_all_the_words_are_shown_without_quotation_marks():
    group = document(FRAME, point(3, 5, 5, extra="..STRENG EVS Inkl i 30\n..OPPHAV nibio\n")).by_serial[3]
    assert point_notes(group)["streng"] == "EVS Inkl i 30"


def test_the_specification_must_name_the_properties():
    with pytest.raises(SpecError, match="fritekst"):
        text = (files("ardig") / "specs/fkb-ar5.yaml").read_text("utf-8")
        parse_specification(text.replace("etter: ARGRUNNF", "etter: 3"))
