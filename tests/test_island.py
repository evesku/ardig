"""Tegne en ny flate inni en annen."""

import random
from math import cos, pi, sin
from pathlib import Path

import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.island import add_island, add_surface
from ardig.merge import merge_surfaces
from ardig.sosi import Document, SosiError
from ardig.topology import EditRejected, check, ring_coordinates, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"
SQUARE = [(2000, 2000), (2000, 4000), (4000, 4000), (4000, 2000)]
ACROSS = [(7000, 9000), (7000, 11000), (9000, 11000), (9000, 9000)]


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def reread(document: Document) -> Document:
    result = Document.from_bytes(document.to_bytes())
    assert check(result) == []
    return result


@pytest.mark.parametrize("line", [SQUARE, SQUARE[::-1], [*SQUARE, SQUARE[0]]])
def test_new_surface_inside_another(document, line):
    result = add_island(document, 5, line)
    assert (result.boundaries, result.surface) == ((9,), 10)
    new = reread(result.document)
    curve = new.by_serial[9]
    assert set(curve.coordinates) == set(SQUARE) and len(curve.points) == 5
    assert curve.points[0].kp == curve.points[-1].kp == 1
    assert curve.values("OBJTYPE") == ["ArealressursGrense"]
    around, island = new.by_serial[5], new.by_serial[10]
    assert [abs(ref) for ref in island.rings[0]] == [9] and len(island.rings) == 1
    assert around.rings[0] == document.by_serial[5].rings[0] and around.points[0].ne == (5000, 5000)
    assert surface_area(new, island) == 400 and surface_area(new, around) == 10025 - 400
    assert island.values("ARTYPE") == ["21"] and island.values("INFORMASJON") == around.values("INFORMASJON")
    for serial in (1, 2, 3, 4, 6, 7, 8):
        assert new.by_serial[serial].text == document.by_serial[serial].text


def test_merge_undoes_it(document):
    new = merge_surfaces(add_island(document, 5, SQUARE).document, 5, 10).document
    assert reread(new).to_bytes() == document.to_bytes()


def test_representation_point_moves_out_of_the_new_surface(document):
    new = reread(add_island(document, 5, [(4000, 4000), (4000, 6000), (6000, 6000), (6000, 4000)]).document)
    assert new.by_serial[5].points[0].ne != (5000, 5000)


def test_islands_inside_the_line_belong_to_the_new_surface(document):
    line = [(3000, 13000), (3000, 17000), (7000, 17000), (7000, 13000)]
    new = reread(add_island(document, 6, line).document)
    assert [{abs(ref) for ref in ring} for ring in new.by_serial[6].rings] == [{1, 3}, {9}]
    assert [{abs(ref) for ref in ring} for ring in new.by_serial[10].rings] == [{9}, {4}]
    assert surface_area(new, new.by_serial[10]) == 1600 - 400
    # Og en øy ved siden av blir liggende.
    new = reread(add_island(document, 6, [(1000, 17000), (1000, 18000), (2000, 18000)]).document)
    assert len(new.by_serial[6].rings) == 3 and len(new.by_serial[10].rings) == 1


@pytest.mark.parametrize(
    ("surface", "line"),
    [
        (5, [(5000, 5000), (5000, 15000), (6000, 15000)]),  # ut av flaten
        (6, [(5000, 13500), (5000, 16500), (3000, 16500)]),  # over øya
        (6, [(4500, 14500), (4500, 15500), (5500, 15500)]),  # inne i øya
        (5, [(2000, 0), (2000, 4000), (4000, 4000)]),  # et hjørne på grensen
        (5, [(2000, 2000), (4000, 4000), (2000, 4000), (4000, 2000)]),  # åttetall
        (5, [(2000, 2000), (3000, 3000), (4000, 4000)]),  # uten areal
    ],
)
def test_lines_that_do_not_fit_are_rejected(document, surface, line):
    with pytest.raises(EditRejected):
        add_island(document, surface, line)


def test_errors(document):
    with pytest.raises(SosiError, match="tre ulike punkt"):
        add_island(document, 5, [(2000, 2000), (3000, 3000), (2000, 2000)])
    with pytest.raises(SosiError, match="finnes ikke"):
        add_island(document, 1, SQUARE)


def total(document) -> float:
    return sum(surface_area(document, group) for group in document.groups if group.name == "FLATE")


@pytest.mark.parametrize("line", [ACROSS, ACROSS[::-1], [*ACROSS[2:], *ACROSS[:2]]])
def test_new_surface_across_two_others(document, line):
    result = add_surface(document, line)
    new = reread(result.document)
    surface = new.by_serial[result.surface]
    assert new.groups[-2] is surface and result.kept == ()
    assert surface_area(new, surface) == 400 and total(new) == total(document)
    # Den tar mest av flate 6, og får egenskapene derfra.
    assert surface.values("ARTYPE") == ["30"] and surface.values("UKJENT_EGENSKAP") == ["beholdes", "urørt"]
    assert surface_area(new, new.by_serial[5]) < surface_area(document, document.by_serial[5])
    # Grensen mellom flatene er borte innenfor linjen, og alle kurver er i bruk.
    used = {abs(ref) for group in new.groups if group.name == "FLATE" for ring in group.rings for ref in ring}
    assert used == {group.serial for group in new.groups if group.name == "KURVE"}
    ring = ring_coordinates(new, surface.rings[0])
    assert set(ACROSS) <= set(ring) and len(ring) == 7  # hjørnene, to steder på den gamle grensen, og starten igjen
    assert [new.by_serial[s].text for s in (3, 4, 7, 8)] == [document.by_serial[s].text for s in (3, 4, 7, 8)]


def test_surface_that_is_cut_in_two_becomes_two(document):
    new = reread(add_surface(document, [(4000, -500), (4000, 11000), (4500, 11000), (4500, -500)]).document)
    kinds = [group.values("ARTYPE")[0] for group in new.groups if group.name == "FLATE"]
    # Det som stikker utenfor alle flatene er ikke med.
    assert sorted(kinds) == ["21", "21", "21", "30", "60"] and total(new) == total(document)


def test_surfaces_inside_the_line_are_untouched(document):
    line = [(3000, 9000), (3000, 17000), (7000, 17000), (7000, 9000)]
    result = add_surface(document, line)
    new = reread(result.document)
    assert result.kept == (7,) and new.by_serial[7].text == document.by_serial[7].text
    assert {abs(ref) for ref in new.by_serial[result.surface].rings[1]} == {4}


def test_new_surface_may_take_a_part_of_an_island(document):
    line = [(3000, 13000), (3000, 15000), (7000, 15000), (7000, 13000)]
    new = reread(add_surface(document, line).document)
    assert surface_area(new, new.by_serial[7]) == 200 and total(new) == total(document)
    assert len(new.by_serial[6].rings) == 2


def test_line_that_begins_and_ends_on_a_boundary(document):
    line = [(0, 2000), (3000, 2000), (3000, 4000), (0, 4000)]
    result = add_surface(document, line)
    new = reread(result.document)
    # Den følger grensen nederst, så det er bare én ny grense.
    assert len(result.boundaries) == 1 and surface_area(new, new.by_serial[result.surface]) == 600


def test_add_surface_errors(document):
    with pytest.raises(SosiError, match="blir ingen ny flate"):
        add_surface(document, [(4000, 14000), (4000, 16000), (6000, 16000), (6000, 14000)])
    with pytest.raises(SosiError, match="ikke i en flate"):
        add_surface(document, [(20000, 0), (20000, 1000), (21000, 0)])


@pytest.mark.parametrize("seed", range(40))
def test_random_surfaces_keep_the_total_area(document, seed):
    pick = random.Random(seed)
    center, size = (pick.randrange(1000, 9000), pick.randrange(6000, 18000)), pick.randrange(800, 6000)
    turns = sorted(pick.random() * 2 * pi for _ in range(pick.randrange(4, 9)))
    line = [(round(center[0] + size * sin(t)), round(center[1] + size * cos(t))) for t in turns]
    new = reread(add_surface(document, line).document)
    assert float(total(new)) == pytest.approx(float(total(document)), abs=0.5)


def test_tool(document):
    registry, _ = load_registry()
    line = [value for point in SQUARE for value in document.to_world(point)]
    result = run_tool(registry, "ny-flate", document, {"linje": line})
    assert result.messages == ("Ny flate 10", "Nye grenser: 9")
    specification = registry.load_specification("fkb-ar5")
    result = run_tool(registry, "ny-flate", document, {"linje": line}, specification)
    assert result.document.by_serial[9].values("ARAVGRTYPE") == ["4206"]
