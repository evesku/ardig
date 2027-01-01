"""Tegne en del av en grense på nytt."""

from decimal import Decimal
from pathlib import Path

import loose_data
import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.redraw import _check_directions, redraw_boundary
from ardig.sosi import Document, SosiError
from ardig.topology import EditRejected, check, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def reread(document: Document) -> Document:
    result = Document.from_bytes(document.to_bytes())
    assert check(result) == []
    return result


def test_only_the_part_between_the_ends_is_replaced(document):
    line = [(3000, 10200), (4000, 12000), (6000, 12000), (7000, 11000), (10000, 10000)]
    result = redraw_boundary(document, line)
    new = reread(result.document)
    assert new.by_serial[1].coordinates == ((0, 10000), *line)
    assert result.surfaces == (5, 6) and result.points_left == ()
    old = document.by_serial[1].text
    assert new.by_serial[1].text == old.replace(
        "6000 9900 ! dette punktet flyttes i testene\n", "4000 12000\n6000 12000\n7000 11000\n"
    )
    assert [g.text for g in new.groups if g.serial != 1] == [g.text for g in document.groups if g.serial != 1]
    total = sum(surface_area(new, new.by_serial[s]) for s in (5, 6))
    assert total == 10025 + 9575


@pytest.mark.parametrize("backwards", [False, True])
def test_ends_between_points(document, backwards):
    line = [(1500, 10100), (2000, 13000), (8000, 9950)]
    result = redraw_boundary(document, line[::-1] if backwards else line)
    new = reread(result.document).by_serial[1]
    assert new.coordinates == ((0, 10000), *line, (10000, 10000))
    assert [p.kp for p in new.points] == [1, None, None, None, 1]


def test_straight_line_removes_points(document):
    new = reread(redraw_boundary(document, [(0, 10000), (10000, 10000)]).document).by_serial[1]
    assert new.coordinates == ((0, 10000), (10000, 10000))
    assert new.text.endswith("..NØ\n0 10000 ...KP 1\n..NØ\n10000 10000 ...KP 1\n")


def test_windows_line_endings_are_kept():
    document = Document.from_bytes(FILE.read_bytes().replace(b"\n", b"\r\n"))
    data = redraw_boundary(document, [(1500, 10100), (2000, 13000), (8000, 9950)]).document.to_bytes()
    assert data.count(b"\n") == data.count(b"\r\n")


def test_closed_curve_changes_on_the_near_side(document):
    # Linjen ligger ved siden med startpunktet, så det er den siden som skal bort.
    line = [(5000, 14000), (3500, 13500), (4000, 15000)]
    new = reread(redraw_boundary(document, line).document)
    points = new.by_serial[4].coordinates
    assert points[0] == points[-1] and (4000, 14000) not in points
    assert set(line) | {(4000, 16000), (6000, 16000), (6000, 14000)} == set(points)
    assert surface_area(new, new.by_serial[7]) > 400
    # Den andre siden er urørt når linjen ligger der.
    line = [(4000, 16000), (5000, 17000), (6000, 16000)]
    new = reread(redraw_boundary(document, line).document)
    assert new.by_serial[4].coordinates == ((4000, 14000), *line, (6000, 14000), (4000, 14000))


def test_representation_point_stays_inside(document):
    # Den nye grensen går forbi representasjonspunktet i flate 5.
    new = reread(redraw_boundary(document, [(0, 10000), (2000, 4500), (8000, 4500), (10000, 10000)]).document)
    assert new.by_serial[5].points[0].ne != (5000, 5000)
    assert new.by_serial[6].points[0].ne == (2000, 18000)


def test_crossing_lines_are_rejected(document):
    for line in (
        [(0, 10000), (5000, 15000), (10000, 10000)],  # over øya
        [(0, 10000), (3000, 16500), (7000, 16500), (10000, 10000)],  # forbi hele øya
    ):
        with pytest.raises(EditRejected):
            redraw_boundary(document, line)


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ([(3000, 10200), (5000, 12000)], "to steder"),
        ([(3000, 10200), (3000, 10200)], "to ulike punkt"),
        ([(0, 10000), (5000, 12000), (5000, 9000), (2000, 13000), (10000, 10000)], "krysser seg selv"),
    ],
)
def test_lines_that_cannot_be_used(document, line, reason):
    with pytest.raises(SosiError, match=reason):
        redraw_boundary(document, line)


def test_heights_and_other_curves_are_refused():
    text = FILE.read_text("utf-8")
    heights = Document(text.replace("3000 10200\n6000 9900 !", "3000 10200\n..NØH\n6000 9900 5 !"))
    with pytest.raises(SosiError, match="har høyder"):
        redraw_boundary(heights, [(0, 10000), (10000, 10000)])
    meeting = Document(text.replace(".PUNKT 8:", ".KURVE 9:\n..NØ\n6000 9900\n6000 9000\n.PUNKT 8:"))
    # Kurve 9 ender midt på kurve 1, og følger med til linjen.
    result = redraw_boundary(meeting, [(0, 10000), (10000, 10000)])
    assert result.adjusted == (9,) and result.document.by_serial[9].coordinates == ((6000, 10000), (6000, 9000))
    through = Document(meeting.text.replace("6000 9900\n6000 9000", "6000 9800\n6000 9900\n6000 9000"))
    with pytest.raises(SosiError, match=".KURVE 9 møter grensen"):
        redraw_boundary(through, [(0, 10000), (10000, 10000)])
    point = Document(text.replace("..NØ\n0 10000\n.SLUTT", "..NØ\n6000 9900\n.SLUTT"))
    assert redraw_boundary(point, [(0, 10000), (10000, 10000)]).points_left == (8,)


def test_extent_in_the_head_follows(document):
    line = [(0, 20000), (5000, 25000), (10000, 20000)]
    head = reread(redraw_boundary(document, line).document).head
    assert head.values("MAX-NØ") == ["6600100", "100250"]
    assert head.values("MIN-NØ") == ["6600000", "100000"]


def test_nearest_boundary_is_replaced(document):
    # Kurve 1, 2 og 3 går alle mellom de to knutepunktene.
    ends = (0, 10000), (10000, 10000)
    assert redraw_boundary(document, [ends[0], (5000, 11000), ends[1]]).curves == (1,)
    assert redraw_boundary(document, [ends[0], (100, 100), (9900, 100), ends[1]]).curves == (2,)
    assert redraw_boundary(document, [ends[0], (100, 19900), (9900, 19900), ends[1]]).curves == (3,)


def test_what_sticks_out_is_cut_off(document):
    line = [(2000, 9000), (2000, 13000), (8000, 13000), (8000, 9000)]
    result = redraw_boundary(document, line)
    new = reread(result.document).by_serial[1].coordinates
    assert new == ((0, 10000), (2000, 10133), (2000, 13000), (8000, 13000), (8000, 9950), (10000, 10000))


HEAD = FILE.read_text("utf-8").split(".KURVE 1:")[0]


def curve(serial: int, *points) -> str:
    rows = [f"{n} {e}" for n, e in points]
    return "\n..NØ\n".join([f".KURVE {serial}:\n..OBJTYPE Grense", f"{rows[0]} ...KP 1", *rows[1:-1], f"{rows[-1]} ...KP 1\n"])


def surface(serial: int, refs: str, n: int, e: int) -> str:
    return f".FLATE {serial}:\n..ARTYPE 21\n..REF {refs}\n..NØ\n{n} {e}\n"


@pytest.fixture
def fields() -> Document:
    """Flate 11 i sør, og flate 12, 13 og 14 ved siden av hverandre i nord."""
    a, b = (5000, 3000), (5000, 7000)
    west, east = (5000, 0), (5000, 10000)
    return Document(
        HEAD
        + curve(1, west, a)
        + curve(2, a, b)
        + curve(3, b, east)
        + curve(4, west, (0, 0), (0, 10000), east)
        + curve(5, west, (10000, 0), (10000, 3000))
        + curve(6, a, (10000, 3000))
        + curve(7, (10000, 3000), (10000, 7000))
        + curve(8, (10000, 7000), b)
        + curve(9, (10000, 7000), (10000, 10000), east)
        + surface(11, ":1 :2 :3 :-4", 1000, 5000)
        + surface(12, ":5 :-6 :-1", 9000, 1000)
        + surface(13, ":6 :7 :8 :-2", 9000, 5000)
        + surface(14, ":-8 :9 :-3", 9000, 9000)
        + ".SLUTT\n"
    )


def total(document: Document) -> Decimal:
    return sum(surface_area(document, g) for g in document.groups if g.name == "FLATE")


@pytest.mark.parametrize("backwards", [False, True])
@pytest.mark.parametrize(("north", "south_area"), [(6000, 5700), (4000, 4300)])
def test_line_past_two_nodes(fields, north, south_area, backwards):
    # Mot nord kortes kurve 6 og 8 inn, og mot sør forlenges de.
    line = [(5000, 1000), (north, 2000), (north, 8000), (5000, 9000)]
    result = redraw_boundary(fields, line[::-1] if backwards else line)
    new = reread(result.document)
    assert (sorted(result.curves), result.adjusted, result.surfaces) == ([1, 2, 3], (6, 8), (11, 12, 13, 14))
    assert new.by_serial[1].coordinates == ((5000, 0), (5000, 1000), (north, 2000), (north, 3000))
    assert new.by_serial[2].coordinates == ((north, 3000), (north, 7000))
    assert new.by_serial[3].coordinates == ((north, 7000), (north, 8000), (5000, 9000), (5000, 10000))
    assert new.by_serial[6].coordinates == ((north, 3000), (10000, 3000))
    assert new.by_serial[8].coordinates == ((10000, 7000), (north, 7000))
    assert surface_area(new, new.by_serial[11]) == south_area
    assert total(new) == total(fields) == 10000
    unchanged = {4, 5, 7, 9, 11, 12, 13, 14}
    assert all(new.by_serial[s].text == fields.by_serial[s].text for s in unchanged)


def test_node_follows_when_the_line_starts_beside_it(fields):
    # Linjen begynner rett vest for knutepunktet, og der er det nærmeste stedet på den.
    result = redraw_boundary(fields, [(5000, 2900), (3000, 2800), (3000, 6000), (5000, 6000)])
    new = reread(result.document)
    assert total(new) == 10000
    assert new.by_serial[6].coordinates[-1] == (10000, 3000)
    assert new.by_serial[6].coordinates[0] == new.by_serial[1].coordinates[-1] == new.by_serial[2].coordinates[0]


def test_line_past_a_whole_surface(document):
    # Linjen ligger utenfor kurve 3, så den er nærmest og byttes ut. Flate 6 blir ikke hoppet over.
    line = [(0, 10000), (100, 25000), (9900, 25000), (10000, 10000)]
    assert redraw_boundary(document, line).curves == (3,)
    # Er det likevel kurve 1 som går dit, blir flate 6 liggende oppå flate 5, og ringen rundt den snur.
    old = document.by_serial[1].text
    moved = Document(document.text.replace(old, curve(1, *line)))
    _check_directions(document, document, range(len(document.groups)))
    with pytest.raises(EditRejected, match="6: linjen går forbi hele flaten"):
        _check_directions(document, moved, [document.groups.index(document.by_serial[6])])


def test_tool(document):
    registry, _ = load_registry()
    line = [6600030, 100102, 6600050, 100120, 6600100, 100100]
    result = run_tool(registry, "tegn-om", document, {"linje": line})
    assert result.messages == ("Tegnet om kurve 1", "Berørte flater: 5, 6")
    assert result.new.geometry == () and result.affected >= {1}


def test_a_line_that_meets_the_boundaries_out_of_order_is_refused():
    loose = loose_data.document(
        loose_data.curve(1, (0, 0), (5000, 0)),
        loose_data.curve(2, (5000, 0), (5000, 20000)),
        loose_data.curve(5, (5000, 0), (10000, 0), (10000, 20000), (5000, 20000)),
        loose_data.curve(6, (5000, 20000), (0, 0)),
    )
    with pytest.raises(SosiError, match="Linjen må"):
        redraw_boundary(loose, [(10000, 2), (0, 0), (8215, 1556), (-1, 0)])
