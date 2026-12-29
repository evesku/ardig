"""Arbeidslisten med treffene som skal gås gjennom."""

import pytest

from ardig.query import Finder
from ardig.rules import SpecError, WorklistDefinition, load_specification, parse_specification
from ardig.sosi import Document
from ardig.worklist import SavedLists, Worklist

HEAD = """.HODE
..TEGNSETT UTF-8
..TRANSPAR
...KOORDSYS 23
...ORIGO-NØ 0 0
...ENHET 0.01
"""


def document(*surfaces: tuple[int, int, int, int]) -> Document:
    rows = (f".FLATE {s}:\n..ARTYPE {kind}\n..NØ\n{n} {e}\n" for s, kind, n, e in surfaces)
    return Document(HEAD + "".join(rows) + ".SLUTT\n")


def make(*surfaces, search="artype 21,22") -> tuple[Worklist, Finder]:
    finder = Finder(document(*surfaces), load_specification("fkb-ar5"))
    return Worklist(finder, finder.parse(search), search), finder


GRID = [(10 * row + column, 21, 1000 - 100 * row, 100 * column) for row in range(1, 4) for column in range(1, 4)]
ORDER = [11, 12, 13, 23, 22, 21, 31, 32, 33]


@pytest.fixture(autouse=True)
def rows_are_strips(monkeypatch):
    monkeypatch.setattr("ardig.worklist.STRIP", 1.3)


def test_order_goes_back_and_forth():
    worklist, _ = make(*GRID, (99, 30, 500, 500))
    assert len(worklist) == 9 and 99 not in worklist and worklist.position is None
    assert [worklist.next() for _ in range(9)] == ORDER
    assert worklist.position == 9 and worklist.next() == 11 and worklist.previous() == 33
    assert worklist.approved == set()


def test_approved_are_skipped_forwards_but_not_backwards():
    worklist, _ = make(*GRID)
    worklist.next()
    assert worklist.toggle(12, 13, 99) and worklist.approved == {12, 13}
    assert worklist.next() == 23 and worklist.previous() == 13
    assert worklist.toggle(12, 11) and worklist.approved == {11, 12, 13}
    assert not worklist.toggle(13) and worklist.approved == {11, 12}
    worklist.toggle(*ORDER)
    assert worklist.next() is None and worklist.position == 3


def test_changes_in_the_document():
    worklist, finder = make(*GRID)
    worklist.toggle(worklist.next())
    assert worklist.next() == 12
    # Den brukeren er på blir skog, og en ny flate kommer til. Listen fortsetter fra samme sted.
    after = [(s, 30 if s == 12 else kind, n, e) for s, kind, n, e in GRID] + [(50, 22, 650, 100)]
    finder.update(document(*after))
    worklist.update()
    assert 12 not in worklist and 50 in worklist and worklist.position is None and worklist.next() == 13
    finder.update(document(*(row for row in after if row[0] != 11)))
    worklist.update()
    assert worklist.approved == set()


def test_progress_is_restored_for_the_same_objects():
    worklist, _ = make(*GRID)
    worklist.toggle(11, 22)
    worklist.visit(13)
    state = worklist.state()
    assert state == {"sok": "artype 21,22", "godkjent": {"11": [900, 100], "22": [800, 200]}, "her": {"13": [900, 300]}}
    other, _ = make(*[(s, kind, n + (s == 22), e) for s, kind, n, e in GRID])
    other.restore(state)
    assert other.approved == {11} and other.position == 3
    assert other.state()["her"] == state["her"]
    assert other.next() == 13 and other.next() == 23
    for bad in (None, [], {"godkjent": 3, "her": [1]}):
        other.restore(bad)


def test_each_search_keeps_its_own_progress():
    lists = SavedLists()
    assert lists.search is None and lists.state() == {}
    first, finder = make(*GRID)
    lists.open(first)
    first.toggle(11)
    lists.keep(first)
    second = Worklist(finder, finder.parse("nr 33"), "nr 33")
    lists.open(second)
    saved = SavedLists(lists.state())
    assert saved.search == "nr 33"
    again = Worklist(finder, finder.parse("arealtype 21 eller 22"), "arealtype 21 eller 22")
    saved.open(again)
    assert again.approved == {11} and saved.search == "arealtype 21 eller 22"


def test_approvals_from_the_old_list_are_kept():
    old = {"11": [900, 100]}
    lists = SavedLists(None, old, "Jordbruksarealer")
    worklist, _ = make(*GRID, search=lists.search)
    lists.open(worklist)
    assert worklist.approved == {11}
    assert SavedLists(None, {}, "Jordbruksarealer").search is None and SavedLists(None, old).search is None
    assert SavedLists(lists.state(), {"12": [900, 200]}, "Jordbruksarealer").state() == lists.state()
    for bad in ([], {"lister": 3}, {"lister": {}, "valgt": []}, {"lister": {"a": 1}, "valgt": "a"}):
        assert SavedLists(bad).search is None


def test_empty_list():
    worklist, _ = make((1, 30, 0, 0))
    assert len(worklist) == 0 and worklist.next() is None and worklist.previous() is None


def test_definition_in_the_specification():
    definition = load_specification("fkb-ar5").worklist
    assert definition == WorklistDefinition("Jordbruksarealer", "ARTYPE", frozenset({"21", "22", "23"}))
    rule = "regler: [{id: A, type: minsteareal, objekttype: F, egenskap: X, daa: {1: 1}}]"
    text = f"navn: N\nversjon: 1\n{rule}\n"
    assert parse_specification(text).worklist is None
    with pytest.raises(SpecError, match="arbeidsliste: mangler verdier"):
        parse_specification(text + "arbeidsliste: {navn: N, egenskap: X}\n")
