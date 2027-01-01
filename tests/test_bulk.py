"""Masseredigering: hvem som får hver verdi, og søket etter det som mangler."""

import pytest

from ardig.details import detail, plan_details, set_details
from ardig.properties import free_text
from ardig.query import Finder
from ardig.rules import load_specification
from ardig.sosi import Document, SosiError

from conftest import FILE


@pytest.fixture
def document() -> Document:
    return Document.from_bytes(FILE.read_bytes())


@pytest.fixture
def specification():
    return load_specification("fkb-ar5")


def test_only_missing_values_are_filled_in_without_overwrite(document, specification):
    first = set_details(document, [1, 5], {"DATAFANGSTDATO": "01.06.2020"}, specification)
    (filling,) = plan_details(first, [1, 2, 5, 6, 8], {"DATAFANGSTDATO": "15.06.2026"}, specification)
    assert filling.value == "20260615"
    assert filling.change == (2, 6)  # Punktet kan ikke ha dato.
    assert (filling.kept, filling.replaced) == (2, 0)
    (filling,) = plan_details(first, [1, 2, 5], {"DATAFANGSTDATO": "15.06.2026"}, specification, overwrite=True)
    assert filling.change == (1, 2, 5)
    assert (filling.kept, filling.replaced) == (0, 2)


def test_each_property_goes_to_the_types_that_can_have_it(document, specification):
    values = {"KLASSIFISERINGSMETODE": "sOrto", "DATAFANGSTDATO": "15.06.2026", "STRENG": "EVE sjekk"}
    plan = plan_details(document, [1, 5], values, specification)
    assert [filling.change for filling in plan] == [(5,), (1, 5), (1, 5)]
    changed = document
    for filling in plan:
        changed = set_details(changed, filling.change, {filling.path: filling.value}, specification)
    assert detail(changed.by_serial[5], "KLASSIFISERINGSMETODE") == "sOrto"
    assert detail(changed.by_serial[1], "DATAFANGSTDATO") == "20260615"
    assert free_text(changed.by_serial[5], "STRENG") == "EVE sjekk" == free_text(changed.by_serial[1], "STRENG")


def test_illegal_value_is_rejected(document, specification):
    with pytest.raises(SosiError):
        plan_details(document, [1], {"DATAFANGSTDATO": "32.13.2026"}, specification)


def test_search_for_missing_required(document, specification):
    def found(text):
        finder = Finder(changed, specification)
        return {record.group.serial for record in finder.find(finder.parse(text))}

    changed = document
    assert found("mangler påkrevd") == {1, 2, 3, 4, 5, 6, 7}
    assert found("flater mangler påkrevd") == {5, 6, 7}
    assert not found("ikke mangler påkrevd")


def test_quality_on_one_line_is_skipped(document, specification):
    """``..KVALITET 24 200`` kan ikke få en underegenskap, og skal ikke stoppe resten."""
    assert document.by_serial[1].values("KVALITET") == ["24", "200"]
    method, visibility = plan_details(
        document, [1, 2], {"KVALITET.DATAFANGSTMETODE": "dig", "KVALITET.SYNBARHET": "0"}, specification, overwrite=True
    )
    assert (method.change, method.locked) == ((2,), 1)
    assert (visibility.change, visibility.locked) == ((2,), 1)
    for filling in (method, visibility):
        document = set_details(document, filling.change, {filling.path: filling.value}, specification)


def test_quality_on_one_line_is_read(document):
    boundary = document.by_serial[1]
    assert detail(boundary, "KVALITET.DATAFANGSTMETODE") == "24"
    assert detail(boundary, "KVALITET.NØYAKTIGHET") == "200"
    assert detail(boundary, "KVALITET.SYNBARHET") == ""
