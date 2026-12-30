"""Danne flater av grenser og punkt, og gjøre dem om til punkt igjen."""

from pathlib import Path

import pytest
from loose_data import FRAME, curve, document, point

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.form import dissolve_surfaces, form_surface, form_surfaces
from ardig.loose import delete_objects
from ardig.sosi import Document, SosiError
from ardig.topology import check, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"


def areas(document) -> dict[int, float]:
    return {g.serial: surface_area(document, g) for g in document.groups if g.name == "FLATE"}


def messages(result) -> list[str]:
    return [place.message for place in result.places]


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_dissolved_surfaces_can_be_formed_again(eol):
    original = Document(FILE.read_text("utf-8").replace("\n", eol))
    loose, serials = dissolve_surfaces(original)
    assert serials == (5, 6, 7) and check(loose) == []
    assert not any(g.name == "FLATE" for g in loose.groups) and "..REF" not in loose.text
    # Egenskapene, serienumrene og alt annet er urørt.
    assert loose.by_serial[5].name == "PUNKT"
    for serial in (5, 6, 7):
        assert loose.by_serial[serial].coordinates == original.by_serial[serial].coordinates
    assert "..UKJENT_EGENSKAP   beholdes   urørt" in loose.text
    assert [loose.by_serial[s].text for s in (1, 2, 3, 4, 8)] == [original.by_serial[s].text for s in (1, 2, 3, 4, 8)]

    result = form_surfaces(loose)
    assert result.formed == (5, 6, 7) and result.cut == () and result.places == ()
    assert areas(Document(result.document.text)) == areas(original)
    assert check(result.document) == []
    assert result.document.text.count("\r\n") == (result.document.text.count("\n") if eol == "\r\n" else 0)


def test_boundaries_are_cut_where_they_meet():
    # Kurve 2 treffer rammen midt på, og kurve 3 krysser kurve 2 og stikker utenfor.
    result = form_surfaces(
        document(
            FRAME,
            curve(2, (0, 10000), (10000, 10000)),
            curve(3, (5000, 0), (5000, 20000)),
            *(point(10 + i, n, e) for i, (n, e) in enumerate([(1000, 1000), (1000, 15000), (9000, 1000), (9000, 15000)])),
        )
    )
    new = Document(result.document.text)
    assert result.formed == (10, 11, 12, 13) and result.cut == (1, 2, 3) and result.places == ()
    assert set(areas(new).values()) == {5000} and check(new) == []


def test_islands_are_left_out_of_the_surface_around():
    hole = curve(2, (4000, 4000), (4000, 6000), (6000, 6000), (6000, 4000), (4000, 4000))
    inner = curve(3, (4500, 4500), (5500, 4500), (5500, 5500), (4500, 5500), (4500, 4500))
    result = form_surfaces(document(FRAME, hole, inner, point(4, 100, 100), point(5, 4100, 4100), point(6, 5000, 5000)))
    assert result.places == () and check(Document(result.document.text)) == []
    assert areas(result.document) == {4: 20000 - 400, 5: 300, 6: 100}


def test_places_without_exactly_one_point_are_reported():
    middle = curve(2, (0, 10000), (10000, 10000))
    result = form_surfaces(document(FRAME, middle, point(3, 100, 100), point(4, 200, 200)))
    assert result.formed == () and all(g.name != "FLATE" for g in result.document.groups)
    assert messages(result) == ["Området har 2 punkt: 3, 4", "Området på 10,00 daa mangler punkt"]
    n, e = result.places[1].ne
    assert 0 < n < 10000 and 10000 < e < 20000

    result = form_surfaces(document(FRAME, point(3, 100, 100), point(4, -500, 200)))
    assert result.formed == (3,) and "ligger ikke inne i et lukket område" in messages(result)[0]


def test_loose_ends_and_doubled_boundaries_are_reported():
    # Den løse enden hindrer ikke at området rundt blir dannet.
    result = form_surfaces(document(FRAME, curve(2, (0, 10000), (5000, 10000)), point(3, 100, 100)))
    assert result.formed == (3,) and areas(result.document) == {3: 20000}
    assert [(p.message, p.ne) for p in result.places] == [("Grensen har en løs ende", (5000, 10000))]

    twice = [curve(s, (0, 10000), (10000, 10000)) for s in (2, 3)]
    result = form_surfaces(document(FRAME, *twice, point(4, 100, 100), point(5, 100, 15000)))
    assert result.formed == (4, 5) and messages(result) == ["To grenser ligger oppå hverandre"]
    assert check(Document(result.document.text)) == []


def test_formed_surfaces_are_kept_when_the_rest_is_formed():
    middle = curve(2, (0, 10000), (10000, 10000))
    first = form_surfaces(document(FRAME, middle, point(3, 100, 100))).document
    text = first.text.replace(".SLUTT", point(40, 100, 15000) + ".SLUTT")
    result = form_surfaces(Document(text))
    assert result.formed == (40,) and result.places == () and result.cut == ()
    assert result.document.by_serial[3].text == first.by_serial[3].text


def test_files_with_nothing_to_form_or_dissolve():
    with pytest.raises(SosiError, match="ingen punkt med arealtype"):
        form_surfaces(document(FRAME))
    with pytest.raises(SosiError, match="ingen grenser"):
        form_surfaces(document(point(1, 0, 0)))
    with pytest.raises(SosiError, match="ingen flater"):
        dissolve_surfaces(document(FRAME, point(2, 0, 0)))


def test_the_tools_tell_what_happened():
    registry = load_registry()[0]
    original = Document.read(FILE)
    loose = run_tool(registry, "fjern-flater", original, {})
    assert loose.messages[0] == "3 flater er gjort om til punkt"
    without = delete_objects(loose.document, [7])
    formed = run_tool(registry, "dann-flater", without, {})
    assert formed.messages[0] == "2 flater er dannet"
    assert [text for text, _ in formed.places] == ["Området på 0,40 daa mangler punkt"]


def test_one_surface_is_formed_and_only_its_boundaries_are_cut():
    # To områder til venstre, og en linje i det østre som stikker ut fra rammen.
    middle = curve(2, (0, 10000), (10000, 10000))
    crossing = curve(5, (5000, 15000), (5000, 25000))
    before = document(FRAME, middle, point(3, 5000, 5000), point(4, 2000, 15000), crossing)
    after, serial, cut = form_surface(before, (before.by_serial[3].coordinates[0]))
    assert serial == 3 and after.by_serial[3].name == "FLATE" and after.by_serial[4].name == "PUNKT"
    assert cut == (1,) and after.by_serial[5].text == before.by_serial[5].text
    assert not check(after) and surface_area(after, after.by_serial[3]) == 10000

    back, serials = dissolve_surfaces(after, {3})
    assert serials == (3,) and back.by_serial[3].name == "PUNKT"


def test_one_surface_tells_why_it_cannot_be_formed():
    middle = curve(2, (0, 10000), (10000, 10000))
    both = document(FRAME, middle, point(3, 5000, 5000), point(4, 2000, 2000))
    for place, text in (((5000, 5000), "har 2 punkt: 3, 4"), ((5000, 15000), "mangler punkt"), ((20000, 0), "lukket")):
        with pytest.raises(SosiError, match=text):
            form_surface(both, place)
    formed, _, _ = form_surface(document(FRAME, middle, point(3, 5000, 5000)), (5000, 5000))
    with pytest.raises(SosiError, match="allerede en flate"):
        form_surface(formed, (5000, 5000))
