"""Bare den nye delen av en grense får nye verdier, og resten er som før."""

from datetime import date

import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.sosi import Document
from ardig.topology import check

HEAD = """.HODE
..TEGNSETT UTF-8
..TRANSPAR
...KOORDSYS 23
...ORIGO-NØ 6600000 100000
...ENHET 0.01
..OMRÅDE
...MIN-NØ 6600000 100000
...MAX-NØ 6600200 100200
"""
PROPERTIES = """..OBJTYPE ArealressursGrense
..ARAVGRTYPE 4206
..IDENT
...LOKALID {}
..DATAFANGSTDATO 19920601
..VERIFISERINGSDATO 20010203
..KVALITET
...DATAFANGSTMETODE fot
...NØYAKTIGHET 50
...SYNBARHET 2
..OPPHAV ok
"""
SHARED = [(0, e) for e in range(0, 10001, 1000)]
"""Den felles grensen går langs nord 0, med et punkt for hver 10. meter."""


def curve(serial, points):
    rows = [f"{n} {e}" for n, e in points]
    middle = "..NØ\n" + "\n".join(rows[1:-1]) + "\n"
    return (
        f".KURVE {serial}:\n{PROPERTIES.format(f'id{serial}')}..NØ\n{rows[0]} ...KP 1\n{middle}..NØ\n{rows[-1]} ...KP 1\n"
    )


def surface(serial, refs, point):
    return f".FLATE {serial}:\n..OBJTYPE ArealressursFlate\n..ARTYPE 21\n..REF {refs}\n..NØ\n{point}\n"


TEXT = (
    HEAD
    + curve(1, SHARED)
    + curve(2, [(0, 10000), (10000, 10000), (10000, 0), (0, 0)])
    + curve(3, [(0, 10000), (-10000, 10000), (-10000, 0), (0, 0)])
    + surface(4, ":1 :2", "5000 5000")
    + surface(5, ":1 :3", "-5000 5000")
    + ".SLUTT\n"
)
PHOTO = date(2025, 6, 14)


@pytest.fixture
def run():
    registry, _ = load_registry()
    specification = registry.load_specification("fkb-ar5")

    def run(tool, values, document=None, photo_date=PHOTO, chosen=None):
        document = document or Document(TEXT)
        after = run_tool(registry, tool, document, values, specification, photo_date, chosen or {}).document
        assert not check(after)
        assert [g.text for g in Document(after.text).groups] == [g.text for g in after.groups if g.text]
        return after

    return run


def move(run, document, place, to):
    """Flytt punktet på stedet, uansett hvilken grense det ligger på nå."""
    for serial, group in document.by_serial.items():
        if group.name == "KURVE" and place in group.coordinates:
            north, east = document.to_world(to)
            number = group.coordinates.index(place) + 1
            return run("flytt", {"kurve": serial, "punkt": number, "til": (north, east)}, document)
    raise AssertionError(place)


def parts(document):
    """Delene av den felles grensen: første og siste øst, dato, metode og IDENT."""
    found = []
    for group in document.by_serial.values():
        if group.name == "KURVE" and group.serial not in (2, 3):
            ends = sorted((group.coordinates[0][1], group.coordinates[-1][1]))
            [day], [method] = group.values("DATAFANGSTDATO"), group.values("DATAFANGSTMETODE")
            found.append((*ends, day, method, *group.values("LOKALID")))
    return sorted(found)


OLD, NEW = ("19920601", "fot"), ("20250614", "dig")


def test_a_moved_point_gives_a_new_part_in_the_middle(run):
    after = move(run, Document(TEXT), (0, 3000), (200, 3000))
    # IDENT følger den lengste delen som er som før.
    assert parts(after) == [(0, 2000, *OLD), (2000, 4000, *NEW), (4000, 10000, *OLD, "id1")]
    new = next(g for g in after.by_serial.values() if g.values("DATAFANGSTDATO") == ["20250614"])
    assert new.values("OPPHAV") == ["ok"] and new.values("NØYAKTIGHET") == ["200"] and new.values("SYNBARHET") == ["0"]
    old = [g for g in after.by_serial.values() if g.values("DATAFANGSTDATO") == ["19920601"]]
    assert all(g.values("NØYAKTIGHET") == ["50"] and g.values("SYNBARHET") == ["2"] for g in old)
    assert "...LOKALID id1\n..DATAFANGSTDATO 19920601" in after.text


def test_new_parts_side_by_side_become_one(run):
    after = move(run, Document(TEXT), (0, 3000), (200, 3000))
    after = move(run, after, (0, 4000), (200, 4000))
    assert parts(after) == [(0, 2000, *OLD), (2000, 5000, *NEW), (5000, 10000, *OLD, "id1")]
    after = move(run, after, (0, 2000), (200, 2000))
    assert parts(after) == [(0, 1000, *OLD), (1000, 5000, *NEW), (5000, 10000, *OLD, "id1")]
    # Et punkt til inne i den nye delen gir ingen ny deling.
    after = move(run, after, (200, 3000), (300, 3000))
    assert parts(after) == [(0, 1000, *OLD), (1000, 5000, *NEW), (5000, 10000, *OLD, "id1")]


def test_a_redrawn_boundary_is_cut_where_the_lines_part(run):
    line = (6600000, 100025, 6600002, 100035, 6600000, 100045)
    after = run("tegn-om", {"linje": line})
    assert parts(after) == [(0, 2500, *OLD), (2500, 4500, *NEW), (4500, 10000, *OLD, "id1")]


def test_a_curve_that_is_new_all_along_keeps_its_identity(run):
    line = (6600000, 100000, 6600003, 100050, 6600000, 100100)
    after = run("tegn-om", {"linje": line})
    assert parts(after) == [(0, 10000, *NEW, "id1")]


def test_nothing_is_cut_when_nothing_is_to_be_set(run):
    values = {"kurve": 1, "punkt": 4, "til": (6600002, 100030)}
    assert parts(run("flytt", values, photo_date=None)) == [(0, 10000, *OLD, "id1")]
    # Klassifiseringsmetoden finnes ikke på grenser.
    after = run("flytt", values, photo_date=None, chosen={"KLASSIFISERINGSMETODE": "sOrto"})
    assert parts(after) == [(0, 10000, *OLD, "id1")]


def test_a_boundary_that_has_the_values_is_not_cut(run):
    text = TEXT.replace("19920601", "20250614").replace("20010203", "20250614").replace(" fot\n", " dig\n")
    text = text.replace("NØYAKTIGHET 50", "NØYAKTIGHET 200").replace("SYNBARHET 2", "SYNBARHET 0")
    after = run("flytt", {"kurve": 1, "punkt": 4, "til": (6600002, 100030)}, Document(text))
    assert parts(after) == [(0, 10000, *NEW, "id1")]


def test_a_moved_junction_gives_one_new_part_on_each_boundary(run):
    after = move(run, Document(TEXT), (0, 0), (100, -500))
    new = [g.coordinates for g in after.by_serial.values() if g.values("DATAFANGSTDATO") == ["20250614"]]
    assert sorted(map(sorted, new)) == [
        [(-10000, 0), (100, -500)],
        [(0, 1000), (100, -500)],
        [(100, -500), (10000, 0)],
    ]
    assert {ident for g in after.by_serial.values() for ident in g.values("LOKALID")} == {"id1", "id2", "id3"}


def test_a_closed_curve_moved_where_it_starts_gives_two_parts(run):
    ring = [(2000, 2000), (2000, 4000), (4000, 4000), (4000, 2000), (2000, 2000)]
    text = TEXT.replace("..REF :1 :2\n", "..REF :1 :2 (:6)\n").replace("\n5000 5000\n", "\n8000 8000\n")
    text = text.replace(".SLUTT\n", curve(6, ring) + surface(7, ":6", "3000 3000") + ".SLUTT\n")
    after = move(run, Document(text), (2000, 2000), (1800, 1800))
    rings = {
        tuple(g.values("DATAFANGSTDATO")): sorted(g.coordinates)
        for g in after.by_serial.values()
        if g.name == "KURVE" and g.serial not in (1, 2, 3)
    }
    assert rings == {
        ("20250614",): [(1800, 1800), (2000, 4000), (4000, 2000)],
        ("19920601",): [(2000, 4000), (4000, 2000), (4000, 4000)],
    }
