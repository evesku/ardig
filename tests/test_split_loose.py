"""Dele en grense uten knutepunkt, så endene kan flyttes og kortes inn hver for seg."""

import pytest

from conftest import FILE
from ardig.sosi import Document, SosiError
from ardig.split import split_boundary
from ardig.topology import move_point, remove_point
from loose_data import curve
from test_remove_point import lines

LINE = ((0, 0), (0, 100), (0, 200), (0, 300))


@pytest.fixture
def split() -> Document:
    return split_boundary(lines(curve(1, *LINE)), 1, (0, 200), loose=True).document


def parts(document: Document):
    first, second = (document.by_serial[serial] for serial in sorted(document.by_serial))
    return first, second


def test_the_ends_are_legal_loose_ends_and_survive_a_new_reading(split):
    first, second = parts(split)
    assert first.points[-1].kp == second.points[0].kp == 999
    assert first.coordinates[-1] == second.coordinates[0] == (0, 200)


def test_each_end_moves_by_itself(split):
    first, second = parts(move_point(split, 1, 2, (50, 200)).document)
    assert first.coordinates[-1] == (50, 200)
    assert second.coordinates[0] == (0, 200)


def test_removing_a_loose_end_shortens_only_that_line(split):
    first, second = parts(remove_point(split, 1, 2).document)
    assert first.coordinates == ((0, 0), (0, 100))
    assert first.points[-1].kp == 999
    assert second.coordinates == ((0, 200), (0, 300))


def test_an_end_dropped_on_the_other_is_joined_again(split):
    moved = move_point(split, 1, 2, (50, 200)).document
    joined = move_point(moved, 1, 2, (0, 200)).document
    first, second = parts(joined)
    assert first.points[-1].kp == second.points[0].kp == 1
    first, second = parts(move_point(joined, 1, 2, (50, 200)).document)
    assert second.coordinates[0] == (50, 200)


def test_a_split_that_exists_can_be_loosened():
    joined = split_boundary(lines(curve(1, *LINE)), 1, (0, 200)).document
    result = split_boundary(joined, 1, (0, 200), loose=True)
    first, second = parts(result.document)
    assert first.points[-1].kp == second.points[0].kp == 999


def test_the_boundary_of_a_surface_stays_together():
    document = Document.read(FILE)
    with pytest.raises(SosiError, match="henge sammen"):
        split_boundary(document, 1, document.by_serial[1].coordinates[1], loose=True)
