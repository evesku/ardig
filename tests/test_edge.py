"""Kantfølging i et syntetisk bilde. Ekte flybilder skal ikke ligge i repoet."""

from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from ardig import edges  # noqa: E402
from ardig.edges import Picture, ahead, choices, sideways, textured, until_boundary  # noqa: E402

from ardig.habits import Style  # noqa: E402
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


def test_the_suggestion_is_smooth_along_a_ragged_edge(edge):
    """En veikant: vegetasjon, en ujevn skulder og en rett kjørebane like utenfor."""
    size = int(100 / edge.RESOLUTION)
    east = np.arange(size) * edge.RESOLUTION
    random = np.random.default_rng(0)
    shoulder = 50 + np.repeat(random.uniform(-1.2, 1.2, size // 6 + 1), 6)[:size]
    pixels = np.full((size, size, 3), (60, 75, 50), dtype=float)
    pixels[east >= shoulder[:, None]] = (140, 130, 105)
    pixels[:, east >= 53] = (185, 180, 170)
    pixels += random.normal(0, 25, pixels.shape)
    image = edge.Picture(np.clip(pixels, 0, 255).astype(np.uint8), 0, 100, edge.RESOLUTION)

    line = [(50.0, 5.0), (50.0, 20.0)]
    for _ in range(2):
        line += ahead(image, line)
    assert line[-1][1] > 60
    directions = [np.degrees(np.arctan2(b[0] - a[0], b[1] - a[1])) for a, b in zip(line, line[1:])]
    assert np.all(np.abs(np.diff(directions)) < 15)


def winding(north):
    return 50 + 14 * np.sin(2 * np.pi * north / 100)


def test_the_suggestion_follows_a_bend_further_than_it_sees_at_once(edge):
    found = ahead(picture(edge, winding), [(float(winding(np.array(n))), float(n)) for n in range(2, 15, 3)])
    assert found[-1][1] > 45
    norths = np.arange(0, 100, 0.2)
    curve = np.column_stack([winding(norths), norths])
    assert max(np.hypot(*(curve - place).T).min() for place in found) < 1


def test_the_suggestion_keeps_the_distance_the_user_has_to_the_edge(edge):
    found = ahead(picture(edge, lambda north: 0 * north + 50), [(51.0, 5.0), (51.0, 25.0)])
    assert found[-1][1] > 60
    assert np.mean([x for x, _ in found]) == pytest.approx(51, abs=0.5)


def test_a_neighbouring_edge_does_not_attract_the_suggestion(edge):
    """En grøft like ved kanten, der fargene på sidene er andre enn langs linjen."""
    image = picture(edge, lambda north: 0 * north + 50)
    columns = np.arange(image.pixels.shape[1]) * edge.RESOLUTION
    image.pixels[:125, (columns > 56) & (columns < 59)] = 10  # Bare nord for 50 m.
    found = ahead(image, [(50.0, 5.0), (50.0, 25.0)])
    assert found[-1][1] > 60
    assert max(abs(x - 50) for x, _ in found) < 1


def test_the_suggestion_stops_where_the_picture_does(edge):
    whole = picture(edge, lambda north: 0 * north + 50)
    solid = np.full((*whole.pixels.shape[:2], 1), 255, dtype=np.uint8)
    line = [(50.0, 5.0), (50.0, 25.0)]
    image = whole._replace(pixels=np.concatenate([whole.pixels, solid], axis=2))
    assert ahead(image, line) == ahead(whole, line)
    image.pixels[: int(40 / edge.RESOLUTION)] = 0  # Mangler nord for 60 m.
    assert 45 < ahead(image, line)[-1][1] < 60
    image.pixels[int(80 / edge.RESOLUTION) :] = 0  # Mangler også under linjen.
    assert ahead(image, line) == []


@pytest.mark.parametrize("radius", [4.0, 7.0])
def test_the_suggestion_follows_a_sharp_bend(edge, radius):
    """Innsiden av et veikryss: kanten går nordover, svinger 90 grader og går videre østover."""
    size = int(100 / edge.RESOLUTION)
    east = np.arange(size) * edge.RESOLUTION
    north = (100 - np.arange(size) * edge.RESOLUTION)[:, None]
    middle = 50 + radius, 45 - radius
    grass = (east > 50) & (north < 45)
    corner = (east < middle[0]) & (north > middle[1])
    grass &= ~corner | (np.hypot(east - middle[0], north - middle[1]) < radius)
    pixels = np.where(grass[..., None], (60, 90, 45), (185, 180, 170)).astype(float)
    pixels += np.random.default_rng(3).normal(0, 12, pixels.shape)
    image = edge.Picture(np.clip(pixels, 0, 255).astype(np.uint8), 0, 100, edge.RESOLUTION)
    found = ahead(image, [(50.0, 10.0), (50.0, 30.0)])
    assert found[-1][0] > 60 and found[-1][1] == pytest.approx(45, abs=0.7)
    turn = np.linspace(np.pi, np.pi / 2, 50)
    outline = np.vstack(
        [
            np.column_stack([np.full(200, 50), np.linspace(10, middle[1], 200)]),
            np.column_stack([middle[0] + radius * np.cos(turn), middle[1] + radius * np.sin(turn)]),
            np.column_stack([np.linspace(middle[0], 100, 200), np.full(200, 45)]),
        ]
    )
    assert max(np.hypot(*(outline - place).T).min() for place in found) < 1.3


def gap_to(*line):
    """Avstanden til en grense gjennom punktene, slik verktøyet gir den."""
    from ardig.edges import distance

    def gap(place, reach):
        away = float(distance(np.array([place]), np.array(line, dtype=float))[0])
        return away if away < reach else None

    return gap


def test_the_suggestion_does_not_join_the_boundary_across_a_ditch():
    line = [(0.0, 10.0), (0.3, 20.0), (0.0, 40.0)]
    assert until_boundary((0.0, 0.0), line, gap_to((1.3, -50), (1.3, 100))) == (line, None)


def test_the_suggestion_is_cut_where_it_slides_across_the_ditch():
    line = [(0.0, 10.0), (0.0, 20.0), (2.5, 30.0), (2.5, 40.0)]
    kept, meeting = until_boundary((0.0, 0.0), line, gap_to((2.5, -50), (2.5, 100)))
    assert meeting is None
    assert kept[:2] == line[:2] and 20 < kept[-1][1] < 25


def test_the_suggestion_ends_on_a_boundary_ahead():
    kept, meeting = until_boundary((0.0, 0.0), [(0.0, 10.0), (0.0, 30.0)], gap_to((-20, 20), (20, 22)))
    assert kept == [(0.0, 10.0)]
    assert meeting[1] == pytest.approx(20, abs=1.5)
    # Også når den kommer skrått inn, uten at grensen lå ved siden av.
    kept, meeting = until_boundary((0.0, 0.0), [(0.0, 60.0)], gap_to((-15, 0), (5, 60)))
    assert kept == [] and 40 < meeting[1] < 47


def road(edge, shade=False):
    """En vei på 4 m fra sør som ender i en halvsirkel 60 m nord, eller som går videre bak en skygge."""
    size = int(100 / edge.RESOLUTION)
    east = np.arange(size) * edge.RESOLUTION
    north = (100 - np.arange(size) * edge.RESOLUTION)[:, None]
    inside = np.abs(east - 50) < 2
    if not shade:
        inside = np.where(north < 58, inside, np.hypot(east - 50, north - 58) < 2)
    pixels = np.where(np.broadcast_to(inside, (size, size))[..., None], (185, 180, 170), (60, 75, 50)).astype(float)
    if shade:
        pixels[(inside & (north > 60) & (north < 70))] = (45, 60, 80)
    pixels += np.random.default_rng(2).normal(0, 12, pixels.shape)
    return edge.Picture(np.clip(pixels, 0, 255).astype(np.uint8), 0, 100, edge.RESOLUTION)


@pytest.mark.parametrize("style", [None, Style(float(np.log(6)), 0.5, float(np.radians(15)))])
@pytest.mark.parametrize("side", [-2, 2])
def test_the_suggestion_turns_around_the_end_of_a_road(edge, side, style):
    image = road(edge)
    line = [(50.0 + side, 10.0), (50.0 + side, 30.0)]
    first = ahead(image, line, style)
    assert 45 < first[-1][1] < 61  # Det første forslaget stopper ved enden, og det neste snur.
    line += first + ahead(image, line + first, style)
    assert line[-1][1] < 50
    assert line[-1][0] == pytest.approx(50 - side, abs=0.7)
    norths = np.arange(0, 58, 0.2)
    turn = np.linspace(0, np.pi, 50)
    outline = np.vstack(
        [
            np.column_stack([np.full(len(norths), 48), norths]),
            np.column_stack([50 + 2 * np.cos(turn), 58 + 2 * np.sin(turn)]),
            np.column_stack([np.full(len(norths), 52), norths]),
        ]
    )
    assert max(np.hypot(*(outline - place).T).min() for place in line) < 1.3


def test_the_suggestion_does_not_turn_at_a_shadow_across_a_road(edge):
    image = road(edge, shade=True)
    line = [(52.0, 10.0), (52.0, 30.0)]
    line += ahead(image, line)
    assert 45 < line[-1][1] < 61
    assert ahead(image, line) == []


def test_a_suggestion_the_same_way_as_a_refused_one_is_a_repeat():
    from ardig.edges import repeats

    refused = [(0.0, 0.0), (40.0, 0.0)]
    assert repeats([(5.0, 0.5), (45.0, 0.5)], refused)
    assert not repeats([(5.0, 0.5), (8.0, 10.0), (8.0, 40.0)], refused)
    assert not repeats([(5.0, 5.0), (45.0, 5.0)], refused)


def test_a_hillshade_edge_between_smooth_and_rough_ground_is_found(edge):
    """I et skyggerelieff har skog og åker ofte samme gråtone, men ikke like jevn overflate."""
    rows = cols = int(100 / edge.RESOLUTION)
    rough = np.arange(cols) * edge.RESOLUTION < arc(100 - np.arange(rows) * edge.RESOLUTION)[:, None]
    noise = np.random.default_rng(1).normal(0, 1, (rows, cols))
    gray = np.clip(160 + noise * np.where(rough, 12, 1), 0, 255).astype(np.uint8)
    image = edge.Picture(np.repeat(gray[..., None], 3, axis=2), 0, 100, edge.RESOLUTION)
    drawn = [(float(arc(np.array(n))), float(n)) for n in (5.0, 15.0, 25.0)]
    assert ahead(image, drawn) == []
    found = ahead(textured(image), drawn)
    assert found[-1][1] > 45
    assert max(abs(x - arc(np.array(y))) for x, y in found) < 2


def test_what_is_missing_in_a_hillshade_is_still_missing(edge):
    pixels = np.full((20, 20, 4), 160, np.uint8)
    pixels[:5, :, 3] = 0
    result = textured(edge.Picture(pixels, 0, 10, edge.RESOLUTION))
    assert result.relief and (result.missing() == (pixels[..., 3] == 0)).all()


def exit_road(radius=6.0):
    """En vei østover med avkjøring nordover fra øst 100, og en avrundet kant inn i den."""
    res = 0.4
    x, y = np.meshgrid(np.arange(0, 220, res), 120 - np.arange(0, 120, res))
    road = (y >= 34) & (y <= 40)
    corner = (x >= 100 - radius) & (x <= 100) & (y >= 40) & (y <= 40 + radius)
    road |= corner & (np.hypot(x - (100 - radius), y - (40 + radius)) >= radius)
    road |= (x >= 100) & (x <= 106) & (y >= 40)
    pixels = np.where(road[..., None], (130, 130, 132), (90, 130, 70)).astype(float)
    pixels += np.random.default_rng(1).normal(0, 6, road.shape)[..., None]
    return Picture(np.clip(pixels, 0, 255).astype(np.uint8), 0.0, 120.0, res)


def test_two_suggestions_at_an_exit_with_the_straight_one_first():
    straight, turn = choices(exit_road(), [(30.0, 40.0), (60.0, 40.0)])
    assert straight[-1][0] > 110 and abs(straight[-1][1] - 40) < 1
    assert turn[-1][1] > 55 and abs(turn[-1][0] - 100) < 1.5


def test_one_suggestion_along_a_road_without_an_exit():
    assert len(choices(exit_road(), [(5.0, 34.0), (30.0, 34.0)])) == 1


def corner(angle):
    """100 x 100 m der kanten går rett nord langs øst 50, og svinger ``angle`` grader mot høyre ved nord 50."""
    east = np.arange(250) * 0.4
    x, y = np.meshgrid(east, 100 - east)
    turned = (x - 50) * np.cos(np.radians(angle)) - (y - 50) * np.sin(np.radians(angle))
    pixels = np.where(np.where(y < 50, x < 50, turned < 0)[..., None], (40, 60, 30), (190, 180, 120))
    noise = np.random.default_rng(1).normal(0, 12, pixels.shape)
    return Picture(np.clip(pixels + noise, 0, 255).astype(np.uint8), 0, 100, 0.4)


def test_a_sharp_corner_is_found_by_searching_sideways():
    image, line = corner(75), [(50.0, 20.0), (50.0, 51.0)]
    assert choices(image, line) == []  # Rett fram er det ingen kant.
    way = sideways(image, line)
    east, north = way[-1]
    assert east > 70 and north == pytest.approx(50 + (east - 50) / np.tan(np.radians(75)), abs=2)
    assert sideways(image._replace(relief=True), line) == []



def test_a_neighbouring_boundary_is_followed_at_the_same_distance():
    neighbour = [(2.0, -5.0), (2.0, 20.0), (8.0, 40.0)]
    line = [(0.0, 0.0), (0.0, 12.0)]
    way = edges.beside(line, [neighbour])
    assert way[-1] == pytest.approx((0.0, 20.0), abs=0.5)
    # Også når naboen er tegnet motsatt vei.
    assert edges.beside(line, [neighbour[::-1]])[-1] == pytest.approx((0.0, 20.0), abs=0.5)


def test_a_boundary_the_line_does_not_run_beside_is_not_followed():
    line = [(0.0, 0.0), (0.0, 12.0)]
    crossing = [(-9.0, 2.0), (9.0, 10.0)]
    far = [(5.0, -5.0), (5.0, 40.0)]
    itself = [(0.1, -5.0), (0.1, 40.0)]
    ending = [(2.0, -5.0), (2.0, 13.0)]
    assert edges.beside(line, [crossing, far, itself, ending]) == []
