"""Tegne en del av en grense på nytt."""

from pathlib import Path

import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.redraw import nearest_curve, redraw_boundary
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
    result = redraw_boundary(document, 1, line)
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
    result = redraw_boundary(document, 1, line[::-1] if backwards else line)
    new = reread(result.document).by_serial[1]
    assert new.coordinates == ((0, 10000), *line, (10000, 10000))
    assert [p.kp for p in new.points] == [1, None, None, None, 1]


def test_straight_line_removes_points(document):
    new = reread(redraw_boundary(document, 1, [(0, 10000), (10000, 10000)]).document).by_serial[1]
    assert new.coordinates == ((0, 10000), (10000, 10000))
    assert new.text.endswith("..NØ\n0 10000 ...KP 1\n..NØ\n10000 10000 ...KP 1\n")


def test_windows_line_endings_are_kept():
    document = Document.from_bytes(FILE.read_bytes().replace(b"\n", b"\r\n"))
    data = redraw_boundary(document, 1, [(1500, 10100), (2000, 13000), (8000, 9950)]).document.to_bytes()
    assert data.count(b"\n") == data.count(b"\r\n")


def test_closed_curve_changes_on_the_near_side(document):
    # Linjen ligger ved siden med startpunktet, så det er den siden som skal bort.
    line = [(5000, 14000), (3500, 13500), (4000, 15000)]
    new = reread(redraw_boundary(document, 4, line).document)
    points = new.by_serial[4].coordinates
    assert points[0] == points[-1] and (4000, 14000) not in points
    assert set(line) | {(4000, 16000), (6000, 16000), (6000, 14000)} == set(points)
    assert surface_area(new, new.by_serial[7]) > 400
    # Den andre siden er urørt når linjen ligger der.
    line = [(4000, 16000), (5000, 17000), (6000, 16000)]
    new = reread(redraw_boundary(document, 4, line).document)
    assert new.by_serial[4].coordinates == ((4000, 14000), *line, (6000, 14000), (4000, 14000))


def test_representation_point_stays_inside(document):
    # Den nye grensen går forbi representasjonspunktet i flate 5.
    new = reread(redraw_boundary(document, 1, [(0, 10000), (2000, 3000), (8000, 3000), (10000, 10000)]).document)
    assert new.by_serial[5].points[0].ne != (5000, 5000)
    assert new.by_serial[6].points[0].ne == (2000, 18000)


def test_crossing_lines_are_rejected(document):
    for line in (
        [(0, 10000), (5000, 15000), (10000, 10000)],  # over øya
        [(0, 10000), (5000, 25000), (10000, 10000)],  # ut av flaten og rundt øya
    ):
        with pytest.raises(EditRejected):
            redraw_boundary(document, 1, line)


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ([(3000, 10200), (5000, 12000)], "samme grense"),
        ([(3000, 10200), (3000, 10200)], "to ulike punkt"),
        ([(0, 10000), (5000, 12000), (5000, 9000), (2000, 13000), (10000, 10000)], "krysser seg selv"),
    ],
)
def test_lines_that_cannot_be_used(document, line, reason):
    with pytest.raises(SosiError, match=reason):
        redraw_boundary(document, 1, line)


def test_heights_and_other_curves_are_refused():
    text = FILE.read_text("utf-8")
    heights = Document(text.replace("3000 10200\n6000 9900 !", "3000 10200\n..NØH\n6000 9900 5 !"))
    with pytest.raises(SosiError, match="har høyder"):
        redraw_boundary(heights, 1, [(0, 10000), (10000, 10000)])
    meeting = Document(text.replace(".PUNKT 8:", ".KURVE 9:\n..NØ\n6000 9900\n6000 9000\n.PUNKT 8:"))
    with pytest.raises(SosiError, match=".KURVE 9 møter grensen"):
        redraw_boundary(meeting, 1, [(0, 10000), (10000, 10000)])
    point = Document(text.replace("..NØ\n0 10000\n.SLUTT", "..NØ\n6000 9900\n.SLUTT"))
    assert redraw_boundary(point, 1, [(0, 10000), (10000, 10000)]).points_left == (8,)


def test_extent_in_the_head_follows(document):
    line = [(0, 20000), (5000, 25000), (10000, 20000)]
    head = reread(redraw_boundary(document, 3, line).document).head
    assert head.values("MAX-NØ") == ["6600100", "100250"]
    assert head.values("MIN-NØ") == ["6600000", "100000"]


def test_nearest_curve(document):
    # Kurve 1, 2 og 3 går alle mellom de to knutepunktene.
    ends = (0, 10000), (10000, 10000)
    assert nearest_curve(document, [1, 2, 3], [ends[0], (5000, 11000), ends[1]]) == 1
    assert nearest_curve(document, [1, 2, 3], [ends[0], (100, 100), (9900, 100), ends[1]]) == 2
    assert nearest_curve(document, [1, 2, 3], [ends[0], (100, 19900), (9900, 19900), ends[1]]) == 3
    assert nearest_curve(document, [1, 2], [ends[0], (5000, 11000)]) is None


def test_tool(document):
    registry, _ = load_registry()
    line = [6600030, 100102, 6600050, 100120, 6600100, 100100]
    result = run_tool(registry, "tegn-om", document, {"kurve": 1, "linje": line})
    assert result.messages == ("Tegnet om kurve 1", "Berørte flater: 5, 6")
    assert result.new.geometry == () and result.affected >= {1}
