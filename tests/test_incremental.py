"""Det som huskes fra dokumentet før en endring, må være likt det som regnes ut fra bunnen."""

from decimal import Decimal

import pytest
from conftest import FILE

from ardig.extensions import load_registry
from ardig.query import Finder
from ardig.session import Session
from ardig.sosi import Document
from ardig.topology import _check_surface, same_outline

STEPS = [
    ("del", {"flate": 5, "linje": [Decimal(v) for v in (6600050, 99990, 6600050, 100110)], "klasse": None}),
    ("flytt", {"kurve": 1, "punkt": 2, "til": [Decimal(6600003), Decimal(100003)]}),
    ("ny-flate", {"linje": [Decimal(v) for v in (6600020, 100020, 6600030, 100020, 6600030, 100030)], "klasse": None}),
]


@pytest.fixture
def session() -> Session:
    registry, _ = load_registry()
    return Session(FILE, registry, registry.load_specification("fkb-ar5"))


def scratch(document: Document) -> dict[int, tuple[int, ...]]:
    found: dict[int, tuple[int, ...]] = {}
    for index, group in enumerate(document.groups):
        if group.name == "FLATE":
            for serial in {abs(ref) for ring in group.rings for ref in ring}:
                found[serial] = (*found.get(serial, ()), index)
    return found


def test_remembered_values_match_a_full_calculation(session):
    for name, values in STEPS:
        before = session.document
        session.run(name, values)
        document = session.document
        assert document is not before
        assert document.surfaces_by_curve == scratch(document)
        for index, group in enumerate(document.groups):
            if group.name == "FLATE":
                assert document.known_problems.get(index, ()) == tuple(_check_surface(document, group))


def test_surfaces_by_curve_survives_several_changes_before_it_is_read(session):
    document = session.document
    assert document.surfaces_by_curve
    serial = max(document.by_serial) + 1
    surface = next(i for i, group in enumerate(document.groups) if group.name == "FLATE")
    copy = document.groups[surface].text.replace(f" {document.groups[surface].serial}:", f" {serial}:", 1)
    more = document.rewrite({}, [copy])
    assert more.rewrite({}, removed=[surface]).surfaces_by_curve == scratch(more.rewrite({}, removed=[surface]))
    assert more.surfaces_by_curve == scratch(more)
    assert document.surfaces_by_curve == scratch(document)


def test_only_a_moved_boundary_gives_a_new_outline(session):
    before = session.document
    index = {group.serial: i for i, group in enumerate(before.groups)}
    session.run("endre", {"objekt": [5], "sett": ["ARTYPE=23"]})
    assert before.groups[index[5]] is not session.document.groups[index[5]]
    assert same_outline(before, session.document, index[5])
    before = session.document
    session.run("flytt", {"kurve": 1, "punkt": 2, "til": [Decimal(6600003), Decimal(100003)]})
    assert not same_outline(before, session.document, index[5])


def test_search_knows_new_values_after_a_change(session):
    finder = Finder(session.document, session.specification)
    assert "STRENG" not in finder._found and "streng" not in finder.properties
    session.run("streng", {"objekt": [5], "tekst": "sjekk"})
    finder.update(session.document)
    assert finder._found["STRENG"] == {"sjekk"}
    assert finder.types_with("STRENG") == {"ArealressursFlate"}
    assert finder.properties["streng"] == "STRENG"
