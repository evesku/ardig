"""Synbarhet 3 der kanten er utydelig, og forslag ved utydelige kanter."""

import pytest

np = pytest.importorskip("numpy")

from ardig.edges import RESOLUTION, Picture, choices, unclear_choice, unclear_stretches  # noqa: E402
from ardig.sosi import Document  # noqa: E402
from ardig.uncertain import mark_uncertain  # noqa: E402
from tests.conftest import FILE  # noqa: E402


def picture(contrast_for_x):
    """100 ganger 40 meter, med en kant langs y = 20 som er så skarp som ``contrast_for_x`` sier."""
    columns, rows = int(100 / RESOLUTION), int(40 / RESOLUTION)
    noise = np.random.default_rng(1).normal(0, 4, (rows, columns, 3))
    half = contrast_for_x(np.arange(columns) * RESOLUTION) / 2
    side = np.where(np.arange(rows) * RESOLUTION < 20, 1, -1)[:, None]
    pixels = np.clip(120 + noise + (side * half[None, :])[..., None], 0, 255).astype(np.uint8)
    return Picture(pixels, 0.0, 40.0, RESOLUTION)


def test_a_sharp_edge_is_certain_and_no_edge_is_not():
    half = picture(lambda x: np.where(x < 50, 100.0, 0.0))
    stretches = unclear_stretches(half, [(0.0, 20.0), (100.0, 20.0)])
    assert len(stretches) == 1
    start, end = stretches[0]
    assert 40 <= start <= 60 and end == 100


def test_a_short_unclear_stretch_is_ignored():
    gap = picture(lambda x: np.where((x > 48) & (x < 52), 0.0, 100.0))
    assert unclear_stretches(gap, [(0.0, 20.0), (100.0, 20.0)]) == []


def test_missing_picture_counts_as_certain():
    empty = picture(lambda x: 0 * x)
    pixels = np.dstack([empty.pixels, np.zeros(empty.pixels.shape[:2], np.uint8)])
    assert unclear_stretches(empty._replace(pixels=pixels), [(0.0, 20.0), (100.0, 20.0)]) == []


def test_a_weak_edge_is_only_proposed_when_asked_for():
    weak = picture(lambda x: np.full_like(x, 5.0))
    line = [(5.0, 20.0), (25.0, 20.0)]
    assert choices(weak, line) == []
    assert unclear_choice(weak, line)


def test_the_boundary_is_divided_where_the_edge_gets_unclear():
    before = Document.read(FILE)
    curves = [c for c in before.by_serial.values() if c.name == "KURVE"]
    first = curves[0]
    copy = first.serial
    # En ny grense et stykke unna de andre, 100 m lang.
    north, east = max(p[0] for c in curves for p in c.coordinates), first.coordinates[0][1]
    unit = float(before.unit)
    step = round(100 / unit)
    line = [(north + step, east), (north + step, east + step)]
    serial = max(before.by_serial) + 1
    text = f".KURVE {serial}:\n..OBJTYPE ArealressursGrense\n..KVALITET\n...SYNBARHET 0\n..NØ\n"
    text += "".join(f"{n} {e}\n" for n, e in line)
    groups = "".join(group.text for group in before.groups[:-1]) + text + before.groups[-1].text
    after = Document.from_bytes(groups.encode("utf-8"))

    result, marked = mark_uncertain(before, after, line, [(40.0, 60.0)])

    new = [c for s, c in result.by_serial.items() if c.name == "KURVE" and s not in before.by_serial]
    values = sorted((c.coordinates[0][1], c.coordinates[-1][1], c.values("SYNBARHET")) for c in new)
    assert [v for *_, v in values] == [["0"], ["3"], ["0"]]
    assert abs(marked - 20) < 0.1
    assert result.by_serial[copy].text == before.by_serial[copy].text


def test_nothing_is_divided_when_everything_is_certain():
    before = Document.read(FILE)
    assert mark_uncertain(before, before, [(0, 0), (1000, 1000)], [])[0] is before
