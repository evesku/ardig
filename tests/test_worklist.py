"""Arbeidslisten med flater som skal gås gjennom."""

import pytest

from ardig.rules import SpecError, WorklistDefinition, load_specification, parse_specification
from ardig.sosi import Document
from ardig.worklist import Worklist

HEAD = """.HODE
..TEGNSETT UTF-8
..TRANSPAR
...KOORDSYS 23
...ORIGO-NØ 0 0
...ENHET 0.01
"""
FIELDS = WorklistDefinition("Jorder", "ARTYPE", frozenset({"21", "22"}))


def document(*surfaces: tuple[int, int, int, int]) -> Document:
    rows = (f".FLATE {s}:\n..ARTYPE {kind}\n..NØ\n{n} {e}\n" for s, kind, n, e in surfaces)
    return Document(HEAD + "".join(rows) + ".SLUTT\n")


GRID = [(10 * row + column, 21, 1000 - 100 * row, 100 * column) for row in range(1, 4) for column in range(1, 4)]


def test_order_goes_back_and_forth(monkeypatch):
    monkeypatch.setattr("ardig.worklist.STRIP", 1.3)
    worklist = Worklist(FIELDS, document(*GRID, (99, 30, 500, 500)))
    assert len(worklist) == 9 and 99 not in worklist
    visited = [worklist.skip() for _ in range(9)]
    assert visited == [11, 12, 13, 23, 22, 21, 31, 32, 33]
    assert worklist.skip() == 11


def test_approve_and_go_back():
    worklist = Worklist(FIELDS, document(*GRID))
    first = worklist.approve()
    second = worklist.approve(first)
    third = worklist.approve(second, 33)
    assert worklist.approved == {first, second, 33}
    assert worklist.back() == second and worklist.approved == {first}
    assert worklist.approve(second) == third
    assert (worklist.back(), worklist.back(), worklist.back()) == (second, first, None)
    assert worklist.approved == set()
    while worklist.approve(worklist.current):
        pass
    assert len(worklist.approved) == 9 and worklist.current is None


def test_changes_in_the_document():
    worklist = Worklist(FIELDS, document(*GRID))
    first = worklist.approve()
    second = worklist.approve(first)
    # Den til vurdering blir skog, og en ny flate kommer til. Listen fortsetter fra samme sted.
    after = [(s, 30 if s == second else kind, n, e) for s, kind, n, e in GRID] + [(50, 22, 650, 100)]
    expected = Worklist(FIELDS, document(*GRID))
    order = [expected.skip() for _ in range(3)]
    worklist.update(document(*after))
    assert second not in worklist and 50 in worklist and worklist.approved == {first}
    assert worklist.approve(second) == order[2]
    worklist.update(document(*(row for row in after if row[0] != first)))
    assert worklist.approved == set()


def test_state_is_restored_for_the_same_surfaces():
    worklist = Worklist(FIELDS, document(*GRID))
    worklist.approve(11, 22)
    state = worklist.state()
    assert state == {"11": [900, 100], "22": [800, 200]}
    moved = [(s, kind, n + (s == 22), e) for s, kind, n, e in GRID]
    other = Worklist(FIELDS, document(*moved))
    other.restore(state)
    assert other.approved == {11}
    for bad in (None, [], {"11": 3}):
        other.restore(bad)
        assert other.approved in ({11}, set())


def test_empty_list():
    worklist = Worklist(FIELDS, document((1, 30, 0, 0)))
    assert len(worklist) == 0 and worklist.approve() is None


def test_definition_in_the_specification():
    definition = load_specification("fkb-ar5").worklist
    assert definition == WorklistDefinition("Jordbruksarealer", "ARTYPE", frozenset({"21", "22", "23"}))
    rule = "regler: [{id: A, type: minsteareal, objekttype: F, egenskap: X, daa: {1: 1}}]"
    text = f"navn: N\nversjon: 1\n{rule}\n"
    assert parse_specification(text).worklist is None
    with pytest.raises(SpecError, match="arbeidsliste: mangler verdier"):
        parse_specification(text + "arbeidsliste: {navn: N, egenskap: X}\n")
