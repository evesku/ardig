"""Et punkt som dras inntil punktet på en annen grense, festes til det og gir et knutepunkt."""

from datetime import date

import pytest

from ardig.evaluation import run_tool
from ardig.extensions import load_registry
from ardig.sosi import Document

from conftest import FILE

# En løs grense i flate 5, med et punkt midt på i (6000, 9000).
NEAR = b""".KURVE 9:\r
..OBJTYPE ArealressursGrense\r
..N\xc3\x98\r
6000 8000 ...KP 1\r
..N\xc3\x98\r
6000 9000\r
7000 9000 ...KP 1\r
"""
TARGET = (6000, 9000)


def content() -> bytes:
    original = FILE.read_bytes()
    near = NEAR if b"\r\n" in original else NEAR.replace(b"\r\n", b"\n")
    return original.replace(b".FLATE 5:", near + b".FLATE 5:")


def ends_at_target(document) -> list[int]:
    curves = [g for g in document.groups if g.name == "KURVE" and TARGET in g.coordinates]
    assert all(TARGET in (g.coordinates[0], g.coordinates[-1]) for g in curves)
    return sorted(g.serial for g in curves)


@pytest.mark.parametrize("photo_date", [None, date(2025, 6, 14)])
def test_moving_onto_a_point_of_another_boundary_makes_a_node(tmp_path, photo_date):
    path = tmp_path / "inn.sos"
    path.write_bytes(content())
    registry = load_registry()[0]
    specification = registry.load_specification("fkb-ar5") if photo_date else None
    result = run_tool(
        registry, "flytt", Document.read(path), {"kurve": 1, "punkt": 3, "til": (6600060, 100090)},
        specification, photo_date,
    )
    assert len(ends_at_target(result.document)) == 4
    assert "Knyttet til nabogrensen" in result.messages


@pytest.fixture
def near_window(window, tmp_path):
    path = tmp_path / "nabo.sos"
    path.write_bytes(content())
    assert window.open(path)
    return window


def test_drag_near_a_point_snaps_and_knits(near_window):
    pytest.importorskip("qgis.gui")
    from test_gui import move_point

    window = near_window
    original = window.workspace.session.document
    move_point(window, (6600060, 100099), (6600060, 100095), (6600060.6, 100090.6))
    document = window.workspace.session.document
    assert len(ends_at_target(document)) == 4
    window.editing.undo()
    assert window.workspace.session.document is original


def test_drag_outside_reach_does_not_snap(near_window):
    pytest.importorskip("qgis.gui")
    from test_gui import move_point

    move_point(near_window, (6600060, 100099), (6600060, 100095), (6600070, 100080))
    document = near_window.workspace.session.document
    assert TARGET not in document.by_serial[1].coordinates
