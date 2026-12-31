"""Dele en grense i to uten å endre flatene."""

from decimal import Decimal

import pytest

from conftest import FILE
from ardig.sosi import Document, SosiError
from ardig.split import split_boundary
from ardig.topology import check, surface_area


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def areas(document: Document) -> dict:
    return {g.serial: surface_area(document, g) for g in document.groups if g.name == "FLATE"}


def properties(document: Document, serial: int) -> list[str]:
    group = document.by_serial[serial]
    return group.values("OBJTYPE") + group.values("ARAVGRTYPE") + group.values("DATAFANGSTDATO")


@pytest.mark.parametrize("index", [1, 2])
def test_a_split_at_a_point_keeps_the_surfaces_and_the_properties(document, index):
    points = document.by_serial[1].coordinates
    result = split_boundary(document, 1, points[index])
    first, second = result.curves
    after = result.document
    assert after.by_serial[first].coordinates == points[: index + 1]
    assert after.by_serial[second].coordinates == points[index:]
    assert properties(after, second) == properties(document, 1)
    assert result.surfaces == (5, 6)
    assert areas(after) == areas(document) and not check(after)


def test_a_split_between_two_points_adds_a_point_on_the_line(document):
    a, b = document.by_serial[1].coordinates[:2]
    middle = ((a[0] + b[0]) // 2, (a[1] + b[1]) // 2)
    result = split_boundary(document, 1, (middle[0], middle[1] + 3))
    first, second = result.curves
    after = result.document
    node = after.by_serial[first].coordinates[-1]
    assert node == after.by_serial[second].coordinates[0] and node not in document.by_serial[1].coordinates
    assert len(after.by_serial[first].points) == 2
    assert areas(after).keys() == areas(document).keys() and not check(after)
    assert all(abs(area - areas(document)[s]) < Decimal("0.5") for s, area in areas(after).items())


@pytest.mark.parametrize("end", [0, -1])
def test_the_end_of_a_boundary_is_not_split(document, end):
    with pytest.raises(SosiError, match="ingenting å dele"):
        split_boundary(document, 1, document.by_serial[1].coordinates[end])
