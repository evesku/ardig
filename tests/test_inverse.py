"""Funksjonene som går motsatt vei: slå sammen grenser og sette inn et punkt."""

from decimal import Decimal

import pytest

from conftest import FILE
from ardig.newparts import join_boundaries
from ardig.sosi import Document, SosiError
from ardig.split import add_vertex, split_boundary
from ardig.topology import check, remove_point, surface_area
from loose_data import curve
from test_remove_point import lines

LINE = ((0, 0), (0, 100), (0, 200), (0, 300))


def areas(document: Document) -> dict:
    return {g.serial: surface_area(document, g) for g in document.groups if g.name == "FLATE"}


def test_a_join_undoes_a_split_of_a_surface_boundary():
    # Kommentarer på punktene ville gått tapt, så slike grenser slås ikke sammen.
    document = Document(Document.read(FILE).text.replace(" ! dette punktet flyttes i testene", ""))
    place = document.by_serial[1].coordinates[1]
    split = split_boundary(document, 1, place).document
    joined, serial = join_boundaries(split, place)
    assert serial == 1 and joined.by_serial[1].coordinates == document.by_serial[1].coordinates
    assert set(joined.by_serial) == set(document.by_serial)
    assert areas(joined) == areas(document) and not check(joined)


@pytest.mark.parametrize("loose", [False, True])
def test_a_join_undoes_a_split_of_a_loose_line(loose):
    split = split_boundary(lines(curve(1, *LINE)), 1, (0, 200), loose).document
    joined, serial = join_boundaries(split, (0, 200))
    assert list(joined.by_serial) == [serial] and joined.by_serial[serial].coordinates == LINE


def test_boundaries_with_different_properties_are_not_joined():
    document = lines(curve(1, (0, 0), (0, 100)), curve(2, (0, 100), (0, 200), extra="..ARAVGRTYPE 3000\n"))
    with pytest.raises(SosiError, match="ulike egenskaper"):
        join_boundaries(document, (0, 100))


def test_a_new_point_can_be_removed_again():
    document = Document.read(FILE)
    a, b = document.by_serial[1].coordinates[:2]
    added = add_vertex(document, 1, ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2))
    assert len(added.by_serial[1].points) == len(document.by_serial[1].points) + 1
    assert all(abs(area - areas(document)[s]) < Decimal("0.5") for s, area in areas(added).items())
    assert remove_point(added, 1, 1).document.by_serial[1].coordinates == document.by_serial[1].coordinates


def test_no_point_is_put_where_there_is_one():
    with pytest.raises(SosiError, match="alt et punkt"):
        add_vertex(lines(curve(1, *LINE)), 1, (0, 100))
