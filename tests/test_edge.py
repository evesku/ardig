"""Kantfølging i et syntetisk bilde. Ekte flybilder skal ikke ligge i repoet."""

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from ardig.edges import ahead  # noqa: E402

from ardig.extensions import load_registry  # noqa: E402
from ardig.sosi import Document, SosiError  # noqa: E402

EXAMPLE = Path(__file__).parent.parent / "examples" / "ardig-kantfolging" / "ardig_kantfolging.py"


@pytest.fixture(scope="module")
def edge():
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location("ardig_kantfolging", EXAMPLE)
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    del sys.modules[spec.name]


def picture(edge, boundary, dark=(40, 60, 30), light=(190, 180, 120)):
    """100 x 100 m. ``boundary`` gir øst for skillet på hver nord."""
    size = int(100 / edge.RESOLUTION)
    east = np.arange(size) * edge.RESOLUTION
    north = 100 - np.arange(size) * edge.RESOLUTION
    pixels = np.where((east < boundary(north)[:, None])[..., None], dark, light)
    noise = np.random.default_rng(1).normal(0, 12, pixels.shape)
    return edge.Picture(np.clip(pixels + noise, 0, 255).astype(np.uint8), 0, 100, edge.RESOLUTION)


def arc(north):
    return 50 + 8 * np.sin(np.pi * north / 100)


def test_line_follows_a_curved_edge(edge):
    clicks = [(float(arc(np.array(n))), n) for n in (5.0, 95.0)]
    line = edge.follow_edge(picture(edge, arc), clicks)
    assert (line[0], line[-1]) == (clicks[0], clicks[-1])
    off = [abs(x - arc(np.array(y))) for x, y in line]
    assert max(off) < 1
    assert 3 < len(line) < 20


def test_the_clicked_edge_is_chosen_over_a_sharper_one(edge):
    image = picture(edge, arc, light=(110, 120, 80))
    columns = np.arange(image.pixels.shape[1]) * edge.RESOLUTION
    image.pixels[:, (columns > 64) & (columns < 70)] = 255
    line = edge.follow_edge(image, [(float(arc(np.array(n))), n) for n in (5.0, 95.0)])
    assert max(abs(x - arc(np.array(y))) for x, y in line) < 1


def test_line_is_straight_without_an_edge(edge):
    clicks = [(20.0, 10.0), (50.0, 50.0), (20.0, 90.0)]
    assert edge.follow_edge(picture(edge, arc, light=(40, 60, 30)), clicks) == clicks


def test_clicks_are_counted_until_the_line_is_close_enough(edge):
    north = np.linspace(5, 95, 91)
    boundary = np.column_stack([arc(north), north])
    straight = edge.count_clicks(boundary, list)
    image = picture(edge, arc)
    assert straight == 3
    assert edge.count_clicks(boundary, lambda clicks: edge.follow_edge(image, clicks)) == 2


def test_tools_need_the_map_window():
    document = Document.read(Path(__file__).parent / "data" / "to_flater.sos")
    tools = load_registry([EXAMPLE])[0].tools
    with pytest.raises(SosiError, match="kartvinduet"):
        tools["mål-kanter"].run(document)


def test_the_suggestion_follows_the_edge_onwards(edge):
    image = picture(edge, arc)
    drawn = [(float(arc(np.array(n))), float(n)) for n in (5.0, 15.0, 25.0)]
    found = ahead(image, drawn)
    assert found[-1][1] > 55
    assert max(abs(x - arc(np.array(y))) for x, y in found) < 1
    assert len(found) < 15


def test_the_suggestion_stops_where_the_edge_does(edge):
    image = picture(edge, arc)
    rows = int(50 / edge.RESOLUTION)
    image.pixels[:rows] = (40, 60, 30)  # Ingen kant nord for 50 m.
    found = ahead(image, [(float(arc(np.array(n))), float(n)) for n in (5.0, 25.0)])
    assert 40 < found[-1][1] < 55


def test_no_suggestion_without_an_edge(edge):
    assert ahead(picture(edge, arc, light=(40, 60, 30)), [(50.0, 5.0), (52.0, 25.0)]) == []
    assert ahead(picture(edge, arc), [(10.0, 5.0), (10.0, 25.0)]) == []
