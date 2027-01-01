"""Deling av flater, med felles grenser og øyer."""

import random
from pathlib import Path

import loose_data
import pytest

from ardig.builtin import split
from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.rules import NewBoundary, SpecError, load_specification
from ardig.sosi import Document, SosiError
from ardig.split import split_surface
from ardig.topology import check, ring_coordinates, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def corners(document, serial, ring=0) -> set:
    return set(ring_coordinates(document, document.by_serial[serial].rings[ring]))


def total(document) -> float:
    return sum(surface_area(document, g) for g in document.groups if g.name == "FLATE")


def test_split_shares_the_new_boundary(document):
    result = split_surface(document, 5, [(3000, -500), (3000, 11000)])
    new = result.document
    assert check(Document(new.text)) == []
    assert result.surfaces == (5, 12) and result.boundaries == (11,)
    assert total(new) == total(document)
    assert surface_area(new, new.by_serial[5]) > surface_area(new, new.by_serial[12])
    assert corners(new, 5) & corners(new, 12) == {(3000, 0), (3000, 10200)}
    # Naboen viser til begge delene av kurven som ble delt.
    assert new.by_serial[6].values("REF") == [":3", ":-9", ":-1", "(:-4)"]
    # Alle egenskapene følger med til den nye flaten.
    assert new.by_serial[12].values("INFORMASJON") == document.by_serial[5].values("INFORMASJON")
    # Dokumentet inn er urørt, og alt som ikke er delt er likt tegn for tegn.
    assert document.to_bytes() == FILE.read_bytes()
    assert [new.by_serial[s].text for s in (3, 4, 7, 8)] == [document.by_serial[s].text for s in (3, 4, 7, 8)]


def test_line_from_corner_to_corner_cuts_no_curve_in_the_middle(document):
    new = split_surface(document, 5, [(0, 0), (10000, 10000)]).document
    assert new.by_serial[1] == document.by_serial[1]
    assert len(new.groups) == len(document.groups) + 3  # kurve 2 i to, ny grense og ny flate
    assert ":2" in new.by_serial[5].text + new.by_serial[11].text
    assert check(new) == []


def test_comments_and_point_properties_follow_their_part(document):
    new = split_surface(document, 5, [(3000, 0), (3000, 10200)]).document
    assert "3000 10200 ...KP 1\n" in new.by_serial[1].text
    assert "! dette punktet flyttes i testene" in new.by_serial[9].text
    assert new.by_serial[9].values("KVALITET") == ["24", "200"]
    assert [p.kp for p in new.by_serial[9].points] == [1, None, 1]


def test_line_through_an_island(document):
    result = split_surface(document, 6, [(5000, 9000), (5000, 21000)])
    new = result.document
    assert check(new) == []
    assert len(result.surfaces) == 2 and len(result.boundaries) == 2
    assert all(len(new.by_serial[s].rings) == 1 for s in result.surfaces)
    assert total(new) == total(document)
    # Flaten inni øya er ikke delt, men grensen dens har fått to nye punkt.
    assert corners(new, 7) - corners(document, 7) == {(5000, 14000), (5000, 16000)}


def test_island_follows_the_part_around_it(document):
    result = split_surface(document, 6, [(2000, 9000), (2000, 21000)])
    new = result.document
    assert [len(new.by_serial[s].rings) for s in result.surfaces] == [2, 1]
    assert "(:-4)" in new.by_serial[6].text
    assert check(new) == []


def test_line_can_cross_several_times():
    # En flate formet som en U, med to armer mot nord.
    text = FILE.read_text(encoding="utf-8").replace("10000 0\n0 0\n", "10000 7000\n2000 7000\n2000 3000\n10000 3000\n10000 0\n0 0\n")
    document = Document(text.replace("5000 5000", "1000 5000"))
    assert check(document) == []
    result = split_surface(document, 5, [(6000, -10), (6000, 12000)])
    assert len(result.surfaces) == 3
    assert check(result.document) == []


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ([(5000, 5000), (5000, 11000)], "starte på grensen"),
        ([(5000, -10), (5000, 5000)], "slutte på grensen"),
        ([(5000, -10), (5000, -500)], "går ikke over"),
        ([(0, 0), (10000, 0)], "går ikke over"),  # langs grensen
        ([(5000, 5000), (5000, 5000)], "to ulike punkt"),
        ([(2000, -10), (2000, 5000), (4000, 5000), (4000, 3000), (1000, 3000), (1000, 11000)], "krysser seg selv"),
        ([(5000, -10), (5000, 5000), (5000, -10)], "krysser seg selv"),
    ],
)
def test_lines_that_do_not_split(document, line, reason):
    with pytest.raises(SosiError, match=reason):
        split_surface(document, 5, line)


def test_line_that_only_reaches_an_island_does_not_split(document):
    with pytest.raises(SosiError, match="deler ikke"):
        split_surface(document, 6, [(5000, 9000), (5000, 14000)])


def test_only_surfaces_can_be_split(document):
    for serial in (1, 99):
        with pytest.raises(SosiError, match="finnes ikke"):
            split_surface(document, serial, [(0, 0), (1, 1)])


def test_heights_are_refused(document):
    text = document.text.replace("..NØ\n10000 0\n0 0\n", "..NØH\n10000 0 5\n0 0 5\n")
    with pytest.raises(SosiError, match="har høyder"):
        split_surface(Document(text), 5, [(3000, -10), (3000, 11000)])


def test_new_objects_get_no_identity_and_keep_line_endings():
    identity = "..IDENT\n...LOKALID abc\n...NAVNEROM test\n"
    text = FILE.read_text(encoding="utf-8").replace("..ARTYPE 21\n", f"..ARTYPE 21\n{identity}").replace("..KVALITET", f"{identity}..KVALITET")
    document = Document(text.replace("\n", "\r\n"))
    new = split_surface(document, 5, [(3000, -10), (3000, 11000)]).document
    assert [s for s, g in new.by_serial.items() if g.values("LOKALID")] == [1, 5]
    assert new.by_serial[12].values("ARTYPE") == ["21"]
    assert new.text.count("\n") == new.text.count("\r\n")
    assert new.groups[-1].name == "SLUTT"


def test_boundary_properties_from_the_specification(document):
    boundary = NewBoundary({"OBJTYPE": "Grense", "KVALITET": {"METODE": "dig", "SYNBARHET": "0"}}, ("ARTYPE", "MANGLER"))
    result = split_surface(document, 5, [(3000, -10), (3000, 11000)], boundary)
    text = result.document.by_serial[11].text
    assert text.startswith(".KURVE 11:\n..OBJTYPE Grense\n..KVALITET\n...METODE dig\n...SYNBARHET 0\n..ARTYPE 21\n..NØ\n")


def test_ar5_describes_a_new_boundary():
    boundary = load_specification("fkb-ar5").new_boundary
    assert boundary.properties["ARAVGRTYPE"] == "4206"
    assert boundary.properties["KVALITET"]["DATAFANGSTMETODE"] == "dig"
    assert "DATAFANGSTDATO" in boundary.from_surface


@pytest.mark.parametrize("new", ["[1]", "{fra_flaten: [A]}", "{egenskaper: {A: 1.5}}", "{egenskaper: {A: 1}, fra_flaten: B}"])
def test_bad_boundary_in_the_specification(tmp_path, new):
    path = tmp_path / "s.yaml"
    path.write_text(
        f"navn: A\nversjon: 1\nny_grense: {new}\nregler:\n"
        "  - {id: M, type: minsteareal, objekttype: F, egenskap: A, daa: {1: 2}}\n"
    )
    with pytest.raises(SpecError):
        load_specification(path)


def test_random_lines_never_make_errors(document):
    """Mange delinger etter hverandre, også av delene. Arealet skal være det samme."""
    registry, _ = load_registry()
    rng = random.Random(4)
    split_count = 0
    for _ in range(150):
        surfaces = [g for g in document.groups if g.name == "FLATE"]
        surface = rng.choice(surfaces)
        ring = ring_coordinates(document, surface.rings[0])
        inside = surface.coordinates[0]
        line = rng.choice(
            [
                [rng.choice(ring), rng.choice(ring)],
                [rng.choice(ring), inside, rng.choice(ring)],
                [(rng.randrange(-99, 10099), rng.randrange(-99, 20099)) for _ in range(3)],
            ]
        )
        world = [value for ne in line for value in document.to_world(ne)]
        try:
            result = run_tool(registry, "del", document, {"flate": surface.serial, "linje": world})
        except SosiError:
            continue
        except ValueError as error:  # avrunding kan gjøre en svært smal del ugyldig
            assert "KRYSSING" in {p.code for p in error.problems} or "REPR" in str(error.problems)
            continue
        split_count += 1
        assert abs(total(result.document) - total(document)) < 2
        document = result.document
    assert split_count > 40
    assert check(Document(document.text)) == []


def test_a_boundary_without_length_does_not_stop_a_split():
    """Slike kan stå i filer som er skadet, og da skal flaten likevel kunne deles."""
    surface = ".FLATE 3:\n..OBJTYPE ArealressursFlate\n..ARTYPE 21\n..REF :1 :2\n..NØ\n5000 5000\n"
    damaged = loose_data.document(loose_data.FRAME, loose_data.curve(2, (0, 0), (0, 0)), surface)
    assert len(split_surface(damaged, 3, [(5000, -10), (5000, 21000)]).surfaces) == 2
