"""Gjenkjenning av AR5 og AR50."""

import pytest

from ardig.extensions import load_registry
from ardig.rules import dataset, load_specification
from ardig.sosi import Document

from conftest import FILE

CATALOG = "..OBJEKTKATALOG\n...KORTNAVN AR50\n...VERSJON 20220523\n"


def read(old: str = "", new: str = "") -> Document:
    text = FILE.read_text(encoding="utf-8").replace(old, new)
    return Document.from_bytes(text.encode("utf-8"))


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("", "", None),
        ("..SOSI-VERSJON 4.5\n", "..SOSI-VERSJON 4.5\n" + CATALOG, "AR50"),
        ("..SOSI-VERSJON 4.5\n", '..OBJEKTKATALOG\n...KORTNAVN "ar5"\n', "AR5"),
        ("..ARTYPE 30\n", "..ARTYPE 30\n..ARKARTSTD AR50S\n", "AR50"),
    ],
)
def test_dataset(old, new, expected):
    assert dataset(read(old, new)) == expected


def test_ar5_rules_are_not_for_ar50():
    assert load_specification("fkb-ar5").not_for == {"AR50"}


def test_ar50_gets_no_specification():
    pytest.importorskip("qgis.gui")
    from ardig.gui.files.module import specification_for

    registry = load_registry()[0]
    assert specification_for(read(), registry).name == "FKB-AR5"
    ar50 = read("..SOSI-VERSJON 4.5\n", "..SOSI-VERSJON 4.5\n" + CATALOG)
    assert specification_for(ar50, registry) is None


def test_ar50_area_types_have_colors():
    pytest.importorskip("qgis.gui")
    from ardig.gui.view.style import AREA_TYPES

    assert AREA_TYPES["10"][1] == AREA_TYPES["11"][1]
    assert AREA_TYPES["20"][1] == AREA_TYPES["21"][1]
