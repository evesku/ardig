"""Sammenslåing av naboflater."""

from pathlib import Path

import pytest

from ardig.evaluation import affected_groups, run_tool
from ardig.extensions import load_registry
from ardig.merge import merge_surfaces, neighbours
from ardig.sosi import Document, SosiError
from ardig.split import split_surface
from ardig.topology import check, ring_coordinates, surface_area

FILE = Path(__file__).parent / "data" / "to_flater.sos"


@pytest.fixture
def document() -> Document:
    return Document.read(FILE)


def reread(document: Document) -> Document:
    """Dokumentet slik det er etter lagring."""
    result = Document.from_bytes(document.to_bytes())
    assert result.by_serial.keys() == document.by_serial.keys()
    assert check(result) == []
    return result


def test_first_surface_keeps_everything_but_the_boundary(document):
    result = merge_surfaces(document, 5, 6)
    assert result.removed == (6, 1)
    new = reread(result.document)
    old, merged = document.by_serial[5], new.by_serial[5]
    assert merged.text == old.text.replace("..REF :1 :2", "..REF :2 :3 (:-4)")
    assert surface_area(new, merged) == 10025 + 9575
    assert [new.by_serial[s].text for s in (2, 3, 4, 7, 8)] == [document.by_serial[s].text for s in (2, 3, 4, 7, 8)]
    assert document.to_bytes() == FILE.read_bytes()


@pytest.mark.parametrize(("first", "second"), [(6, 7), (7, 6)])
def test_island_and_surrounding_surface(document, first, second):
    new = reread(merge_surfaces(document, first, second).document)
    assert new.by_serial[first].rings == ((3, -1),)
    assert surface_area(new, new.by_serial[first]) == 9975


def test_merge_undoes_a_split(document):
    split = split_surface(document, 6, [(5000, 9000), (5000, 21000)])
    # Linjen gikk gjennom øya, så delene har to felles grenser med øya mellom.
    new = reread(merge_surfaces(split.document, *split.surfaces).document)
    before, after = document.by_serial[6], new.by_serial[6]
    assert surface_area(new, after) == surface_area(document, before)
    assert len(after.rings) == 2
    for i in range(2):
        old, ring = ring_coordinates(document, before.rings[i]), ring_coordinates(new, after.rings[i])
        assert set(old) <= set(ring)


def test_removed_groups_keep_the_numbers_of_the_others(document):
    new = merge_surfaces(document, 5, 6).document
    assert len(new.groups) == len(document.groups)
    assert affected_groups(document, new) == affected_groups(new, document) == {1, 5, 6, 7}
    assert new.groups_at((3000, 10200)) == []
    assert new.groups_at((0, 10000)) == [2, 3, 8]
    # Et senere objekt får ikke et nummer som er i bruk.
    later = split_surface(new, 5, [(2000, -10), (2000, 21000)]).document
    reread(later)


def test_neighbours(document):
    numbers = {g.serial: neighbours(document, g) for g in document.groups if g.name == "FLATE"}
    serials = {serial: {document.groups[i].serial for i in found} for serial, found in numbers.items()}
    assert serials == {5: {6}, 6: {5, 7}, 7: {6}}


@pytest.mark.parametrize(
    ("first", "second", "reason"),
    [(5, 7, "ingen felles grense"), (5, 5, "seg selv"), (5, 1, "finnes ikke"), (99, 5, "finnes ikke")],
)
def test_surfaces_that_cannot_be_merged(document, first, second, reason):
    with pytest.raises(SosiError, match=reason):
        merge_surfaces(document, first, second)


def test_boundary_used_by_a_third_surface_is_not_removed(document):
    third = ".FLATE 9:\n..OBJTYPE Annet\n..REF :1 :2\n..NØ\n5000 5000\n.SLUTT"
    shared = Document(document.text.replace(".SLUTT", third))
    with pytest.raises(SosiError, match="tredje flate"):
        merge_surfaces(shared, 5, 6)


def test_the_head_cannot_be_removed(document):
    with pytest.raises(SosiError, match="kan ikke fjernes"):
        document.rewrite({}, removed=[0])


def test_tool_checks_the_result(document):
    registry, _ = load_registry()
    result = run_tool(registry, "slå-sammen", document, {"flate": 5, "med": 6})
    assert result.messages[0] == "Flate 6 er slått sammen med 5"
    assert result.changed.geometry == ()
