"""Tegne en ny flate inni en annen."""

from pathlib import Path

import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.island import add_island
from ardig.merge import merge_surfaces
from ardig.sosi import Document, SosiError
from ardig.topology import EditRejected, check, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"
SQUARE = [(2000, 2000), (2000, 4000), (4000, 4000), (4000, 2000)]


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
    assert (result.boundary, result.surface) == (9, 10)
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


def test_tool(document):
    registry, _ = load_registry()
    line = [value for point in SQUARE for value in document.to_world(point)]
    result = run_tool(registry, "ny-flate", document, {"i": 5, "linje": line})
    assert result.messages == ("Ny flate 10 i flate 5", "Nye grenser: 9")
    specification = registry.load_specification("fkb-ar5")
    result = run_tool(registry, "ny-flate", document, {"i": 5, "linje": line}, specification)
    assert result.document.by_serial[9].values("ARAVGRTYPE") == ["4206"]
