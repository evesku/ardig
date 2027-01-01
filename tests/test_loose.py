"""Nye grenser og punkt der flatene ikke er dannet."""

from datetime import date

import pytest
from loose_data import FRAME, curve, document, point

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.form import form_surfaces
from ardig.loose import add_boundary, add_point, delete_objects, move_area_point
from ardig.rules import NewBoundary, SpecError, load_specification, parse_specification
from ardig.sosi import Document, SosiError

PLAIN = NewBoundary({"OBJTYPE": "ArealressursGrense"}, ("OPPHAV",), {"OPPHAV": "nibio"})


@pytest.fixture
def loose() -> Document:
    return document(FRAME, point(2, 5000, 5000))


def test_new_boundary_is_cut_where_it_meets_others(loose):
    result = add_boundary(loose, [(0, 10000), (10000, 10000)], PLAIN, {})
    assert result.cut == (1,) and len(result.boundaries) == 1
    group = result.document.by_serial[result.boundaries[0]]
    assert list(group.coordinates) == [(0, 10000), (10000, 10000)]
    assert group.values("OPPHAV") == ["nibio"]
    # Den neste grensen krysser den nye, og blir to.
    again = add_boundary(result.document, [(5000, 0), (5000, 20000)], PLAIN, {"OPPHAV": "komm"})
    assert len(again.boundaries) == 2 and result.boundaries[0] in again.cut
    assert again.document.by_serial[again.boundaries[0]].values("OPPHAV") == ["komm"]
    assert form_surfaces(again.document).cut == ()


def test_boundaries_that_are_refused(loose):
    with pytest.raises(SosiError, match="minst to"):
        add_boundary(loose, [(1, 1), (1, 1)], PLAIN, {})
    with pytest.raises(SosiError, match="går tilbake oppå seg selv"):
        add_boundary(loose, [(1000, 1000), (1000, 3000), (2000, 3000), (1000, 2000), (1000, 1000)], PLAIN, {})
    with pytest.raises(SosiError, match="går tilbake oppå seg selv"):
        add_boundary(loose, [(1000, 1000), (1000, 3000), (1000, 2000)], PLAIN, {})
    with pytest.raises(SosiError, match="alt en grense"):
        add_boundary(loose, [(0, 0), (10000, 0)], PLAIN, {})
    formed = form_surfaces(loose).document
    with pytest.raises(SosiError, match="går inn i flate 2.*Del flate"):
        add_boundary(formed, [(0, 10000), (10000, 10000)], PLAIN, {})
    with pytest.raises(SosiError, match="ligger i flate 2"):
        add_point(formed, (100, 100), {"ARTYPE": "21"})


def test_boundary_back_to_its_start_is_a_ring(loose):
    ring = [(1000, 1000), (3000, 1000), (3000, 3000), (1000, 3000), (1000, 1000)]
    result = add_boundary(loose, ring, PLAIN, {})
    assert len(result.boundaries) == 1 and result.cut == ()
    assert list(result.document.by_serial[result.boundaries[0]].coordinates) == ring
    assert form_surfaces(result.document).cut == ()


def lines(result) -> list[list[tuple[int, int]]]:
    return [list(result.document.by_serial[serial].coordinates) for serial in result.boundaries]


def test_boundary_gets_a_node_where_it_crosses_itself(loose):
    result = add_boundary(loose, [(1000, 1000), (3000, 3000), (3000, 1000), (1000, 3000)], PLAIN, {})
    assert lines(result) == [
        [(1000, 1000), (2000, 2000)],
        [(2000, 2000), (3000, 3000), (3000, 1000), (2000, 2000)],
        [(2000, 2000), (1000, 3000)],
    ]
    assert form_surfaces(result.document).cut == ()
    # Det siste punktet kan også settes rett på linjen.
    ending_on_it = [(1000, 1000), (1000, 3000), (3000, 3000), (3000, 2000), (1000, 2000)]
    assert [line[-1] for line in lines(add_boundary(loose, ending_on_it, PLAIN, {}))] == [(1000, 2000)] * 2


def test_ring_that_crosses_itself_is_cut_there(loose):
    # Det siste stykket krysser det andre.
    ring = [(1000, 1000), (3000, 1000), (3000, 3000), (2000, 500), (1000, 1000)]
    result = add_boundary(loose, ring, PLAIN, {})
    assert len(result.boundaries) == 2 and result.cut == ()
    assert form_surfaces(result.document).cut == ()


def test_ring_over_a_boundary_is_only_cut_where_they_meet(loose):
    # Ringen går over den nederste rammen, med startpunktet utenfor.
    ring = [(-1000, 1000), (1000, 1000), (1000, 3000), (-1000, 3000), (-1000, 1000)]
    result = add_boundary(document(FRAME, point(2, 5000, 5000)), ring, PLAIN, {})
    assert len(result.boundaries) == 2


def test_area_in_the_head_grows_with_new_objects(loose):
    new, _ = add_point(loose, (12000, 21000), {"OBJTYPE": "ArealressursFlate", "ARTYPE": "30"})
    assert "...MAX-NØ 6600120 100210" in new.head.text


def test_points_are_added_moved_and_deleted(loose):
    new, serial = add_point(loose, (2000, 3000), {"OBJTYPE": "ArealressursFlate", "ARTYPE": "30"})
    assert serial == 3 and new.by_serial[3].values("ARTYPE") == ["30"]
    moved = move_area_point(new, 3, (4000, 3000))
    assert list(moved.by_serial[3].coordinates) == [(4000, 3000)]
    assert moved.by_serial[2].text == loose.by_serial[2].text
    assert delete_objects(moved, [3]).text == loose.text
    with pytest.raises(SosiError, match="ikke et punkt med arealtype"):
        move_area_point(loose, 1, (0, 0))


def test_only_loose_objects_are_deleted(loose):
    assert set(delete_objects(loose, [1]).by_serial) == {2}
    formed = form_surfaces(loose).document
    for serial, message in ((1, "grensen til flate 2"), (2, "Slå den sammen"), (9, "finnes ikke")):
        with pytest.raises(SosiError, match=message):
            delete_objects(formed, [serial])


def test_tools_use_the_specification_and_the_photo_date(loose):
    registry, specification = load_registry()[0], load_specification("fkb-ar5")
    dates = date(2025, 6, 14)

    def run(document, tool, values, photo_date=None):
        return run_tool(registry, tool, document, values, specification, photo_date)

    line = {"linje": [6600000, 100100, 6600100, 100100]}
    result = run(loose, "ny-grense", line, dates)
    new = max(result.document.by_serial.values(), key=lambda g: g.serial)
    assert new.values("ARAVGRTYPE") == ["4206"] and new.values("DATAFANGSTDATO") == ["20250614"]
    assert new.values("OPPHAV") == ["nibio"]
    values = {"sted": [6600050, 100150], "sett": ["ARTYPE=21", "ARTRESLAG=99", "ARSKOGBON=99", "ARGRUNNF=44"]}
    result = run(result.document, "nytt-punkt", values, dates)
    assert result.document.groups[-2].values("OBJTYPE") == ["ArealressursFlate"]
    assert not any("fotodatoen" in text for text in result.messages)
    assert "fotodatoen er ikke valgt" in " ".join(run(loose, "ny-grense", line).messages)


def test_keys_in_the_specification():
    text = "navn: N\nversjon: 1\nregler: [{id: A, type: minsteareal, objekttype: F, egenskap: X, daa: {1: 1}}]\n"
    parsed = parse_specification(text + "nytt_punkt: {opphav: x}\nny_grense: {egenskaper: {A: 1}, uten_flate: {b: 2}}\n")
    assert parsed.new_point == {"OPPHAV": "x"} and parsed.new_boundary.alone == {"B": "2"}
    assert parse_specification(text).new_point == {}
    with pytest.raises(SpecError, match="nytt_punkt må ha én verdi"):
        parse_specification(text + "nytt_punkt: [1]\n")


def test_new_boundaries_get_unused_serials():
    result = add_boundary(document(FRAME, curve(7, (0, 5000), (10000, 5000))), [(0, 9000), (10000, 9000)], PLAIN, {})
    serials = [g.serial for g in result.document.groups if g.serial is not None]
    assert len(serials) == len(set(serials)) and min(result.boundaries) > 7


@pytest.mark.parametrize(
    "start",
    [
        (2000, 4000),  # I enden.
        (1500, 2500),  # Inne på grensen, rett på linjestykket.
        (1667, 3000),  # Inne på grensen, avrundet til filens enhet.
    ],
)
def test_a_boundary_that_extends_another_is_not_drawn_on_top_of_it(start):
    old = curve(1, (1000, 1000), (2000, 4000), extra="..OPPHAV ok\n")
    result = add_boundary(document(old), [start, (3000, 7000)], PLAIN, {})

    first, new = (group for group in result.document.groups if group.name == "KURVE")
    assert list(first.coordinates) == [(1000, 1000), (2000, 4000)] and not result.cut
    assert list(new.coordinates) == [(2000, 4000), (3000, 7000)] and result.boundaries == (new.serial,)
