"""Fjerne ett punkt på en grense."""

import pytest

from conftest import FILE
from ardig.sosi import Document, SosiError
from ardig.topology import EditRejected, check, remove_point


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def curve(serial: int, *rows: str) -> str:
    body = "\n".join(rows)
    return f".KURVE {serial}:\n..OBJTYPE ArealressursGrense\n..NØ\n{body}\n"


def lines(*groups: str) -> Document:
    head = (
        ".HODE\n..TEGNSETT UTF-8\n..TRANSPAR\n...KOORDSYS 23\n...ORIGO-NØ 0 0\n...ENHET 1\n"
        "..OMRÅDE\n...MIN-NØ 0 0\n...MAX-NØ 1000 1000\n"
    )
    return Document(head + "".join(groups) + ".SLUTT\n")


def test_only_the_line_of_the_point_disappears(document):
    result = remove_point(document, 1, 1)
    assert result.curves == (1,) and result.surfaces == (5, 6)
    assert result.document.text == document.text.replace("3000 10200\n", "")
    assert not check(result.document)


def test_a_comment_on_the_line_is_kept(document):
    text = remove_point(document, 1, 2).document.text
    assert "3000 10200\n! dette punktet flyttes i testene\n..NØ\n10000 10000 ...KP 1" in text


def test_an_empty_coordinate_heading_is_removed():
    before = lines(curve(1, "0 0 ...KP 1", "..NØ", "10 5", "..NØ", "20 0 ...KP 1"))
    after = remove_point(before, 1, 1).document
    assert after.text == before.text.replace("..NØ\n10 5\n", "")


def test_two_curves_meeting_end_to_end_get_a_new_joint():
    before = lines(
        curve(1, "0 0 ...KP 1", "10 10", "20 20 ...KP 1"),
        curve(2, "20 20 ...KP 1", "30 0 ...KP 1"),
    )
    after = remove_point(before, 2, 0).document
    assert after.by_serial[1].coordinates == ((0, 0), (10, 10))
    assert after.by_serial[2].coordinates == ((10, 10), (30, 0))
    assert [point.kp for point in after.by_serial[1].points] == [1, 1]


def test_the_joint_of_a_ring_can_be_removed():
    before = lines(curve(1, "0 0 ...KP 1", "0 10", "10 10", "10 0", "0 0 ...KP 1"))
    after = remove_point(before, 1, 0).document.by_serial[1]
    assert after.coordinates == ((0, 10), (10, 10), (10, 0), (0, 10))
    assert [point.kp for point in after.points] == [1, None, None, 1]


def test_a_node_stays(document):
    with pytest.raises(SosiError, match="flere grenser"):
        remove_point(document, 1, 0)


@pytest.mark.parametrize("points", [("0 0", "10 10"), ("0 0", "0 10", "10 10", "0 0")])
def test_a_curve_keeps_enough_points(points):
    with pytest.raises(SosiError, match="for få punkt"):
        remove_point(lines(curve(1, *points)), 1, 1)


def test_the_line_may_not_cross_a_loose_boundary():
    before = lines(curve(1, "0 0", "20 10", "0 20"), curve(2, "10 0", "10 9"), curve(3, "5 10", "-5 10"))
    with pytest.raises(EditRejected, match="krysset"):
        remove_point(before, 1, 1)


def test_the_line_may_not_break_a_surface(document):
    # Uten dette punktet går grensen rundt øya feil vei, så punktet til flaten havner utenfor.
    moved = Document(document.text.replace("5000 5000\n", "3000 10100\n"))
    with pytest.raises(EditRejected):
        remove_point(moved, 1, 1)


def test_removing_the_tip_of_a_spike_leaves_no_double_point():
    spike = lines(curve(1, "0 0", "0 100", "50 100", "0 100", "0 200"))
    result = remove_point(spike, 1, 2)
    assert result.document.by_serial[1].coordinates == ((0, 0), (0, 100), (0, 200))
