"""Sette og fjerne knutepunkt i kjernen."""

import pytest

from ardig.node import find_crossing, remove_node, set_node
from ardig.sosi import SosiError
from loose_data import FRAME, curve, document


def lines(doc):
    return sorted(group.coordinates for serial, group in doc.by_serial.items() if serial != 1)


def test_a_crossing_is_found_split_and_joined_again():
    before = document(FRAME, curve(2, (1000, 1000), (7000, 7000)), curve(3, (1000, 7000), (7000, 1000)))
    place = find_crossing(before, (4050, 3980), 200)
    assert place == (4000, 4000)
    after, parts = set_node(before, place)
    assert len(parts) == 4 and find_crossing(after, place, 200) is None
    back, _ = remove_node(after, place)
    assert lines(back) == lines(before)


def test_a_line_ending_on_another_gets_a_node_and_loses_it():
    before = document(FRAME, curve(2, (5000, 2000), (5000, 8000)), curve(3, (5000, 5000), (8000, 5000)))
    place = find_crossing(before, (5000, 5000), 100)
    after, _ = set_node(before, place)
    assert len(lines(after)) == 3
    back, _ = remove_node(after, place)
    assert lines(back)[0] == ((5000, 2000), (5000, 5000), (5000, 8000)) and len(lines(back)) == 2


def test_what_cannot_be_done_is_explained():
    doc = document(FRAME, curve(2, (5000, 2000), (5000, 5000)), curve(3, (5000, 5000), (5000, 8000)))
    with pytest.raises(SosiError, match="alt et knutepunkt"):
        set_node(doc, (5000, 5000))
    with pytest.raises(SosiError, match="Slå sammen grenser"):
        remove_node(doc, (5000, 5000))
    with pytest.raises(SosiError, match="ikke to grenser"):
        set_node(doc, (5000, 3000))
