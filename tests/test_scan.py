"""Skanning av kartet rute for rute."""

import json
from pathlib import Path

import pytest

from ardig.form import dissolve_surfaces
from ardig.scan import Scan, Tile
from ardig.sosi import Document

FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def scan() -> Scan:
    """Kartet er 100 meter mot nord og 200 meter mot øst."""
    return Scan(Document.read(FILE))


def test_cells_cover_the_surfaces(scan):
    assert (scan.north, scan.west, scan.rows, scan.columns) == (6600100, 100000, 125, 250)
    assert len(scan.cells) == 125 * 250 and scan.share == 0


def test_cells_outside_the_surfaces_are_left_out():
    text = FILE.read_text("utf-8").replace("0 20000\n10000 20000", "0 20000")
    scan = Scan(Document(text))
    # Den østre flaten er nå en trekant, og hjørnet i nordøst er tomt.
    assert (0, 0) in scan.cells and (124, 240) in scan.cells and (0, 240) not in scan.cells
    assert len(scan.cells) == pytest.approx(125 * 250 * 0.75, rel=0.01)


def test_tiles_go_back_and_forth_until_all_is_seen(scan):
    visited = []
    while tile := scan.move(60, 80):
        visited.append((round(6600100 - tile.north), round(tile.east - 100000)))
        scan.approve()
    # Rutene er 57 × 76 meter uten overlappingen.
    assert visited == [(28, 38), (28, 114), (28, 190), (86, 190), (86, 114), (86, 38)]
    assert scan.share == 1 and scan.current is None


def test_back_and_new_size(scan):
    first = scan.move(60, 80)
    scan.approve()
    share = scan.share
    second = scan.move(60, 80)
    scan.approve()
    assert scan.back() == second and scan.share == share
    # Mindre ruter fortsetter fra samme sted.
    smaller = scan.move(30, 40)
    assert abs(smaller.east - second.east) < 40 and smaller.north > 6600050
    assert scan.back() == first and scan.share == 0 and scan.back() is None


def test_places_beside_the_tile_count_too(scan):
    scan.move(60, 80)
    scan.approve(Tile(6600010, 100190, 20, 20))
    assert (124, 249) in scan.seen and (0, 0) in scan.seen and (124, 0) not in scan.seen


def test_state(scan):
    scan.move(60, 80)
    scan.approve()
    state = json.loads(json.dumps(scan.state()))
    other = Scan(Document.read(FILE))
    other.restore(state)
    assert other.seen == scan.seen
    for bad in (None, [], {"ramme": state["ramme"], "sett": 3}, {**state, "ramme": [0]}):
        other = Scan(Document.read(FILE))
        other.restore(bad)
        assert other.seen == set()


def test_document_without_surfaces():
    text = FILE.read_text("utf-8").split(".KURVE 1:")[0] + ".SLUTT\n"
    scan = Scan(Document(text))
    assert scan.move(10, 10) is None and scan.share == 1


def test_without_surfaces_everything_between_the_outer_boundaries_is_scanned(scan):
    loose, _ = dissolve_surfaces(Document.read(FILE))
    assert Scan(loose).cells == scan.cells
