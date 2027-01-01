"""Forslag lært av linjer, med oppdiktede bilder."""

import pytest

np = pytest.importorskip("numpy")

from ardig import learned  # noqa: E402
from ardig.edges import Picture  # noqa: E402


def picture(seed=0, east=100.0, slope=0.0):
    """200 x 200 m med en kant fra (``east``, 0) mot nord, og litt støy."""
    random = np.random.default_rng(seed)
    dark, light = random.integers(20, 90, 3), random.integers(120, 220, 3)
    at_east = (np.arange(500) + 0.5) * 0.4
    north = 200 - (np.arange(500) + 0.5)[:, None] * 0.4
    west = (at_east < east + slope * north)[..., None]
    pixels = np.where(west, dark, light) + random.normal(0, 6, (500, 500, 3))
    return Picture(np.clip(pixels, 0, 255).astype(np.uint8), 0, 200, 0.4)


def line(slope=0.0, *norths):
    return [(100 + slope * north, float(north)) for north in norths]


def lesson(seed):
    slope = (seed % 5 - 2) / 10
    photo, drawn = picture(seed, slope=slope), line(slope, 30, 60, 80, 100, 120, 150)
    places = [(drawn[i - 2 : i], photo) for i in (2, 3, 4)]
    return learned.examples(((tail, learned.crop(own, tail)) for tail, own in places), drawn)


@pytest.fixture(scope="module")
def memory(tmp_path_factory):
    """Nok linjer til å trene på, med lavere krav enn i programmet."""
    patch = pytest.MonkeyPatch()
    patch.setattr(learned, "MANY", 20)
    patch.setattr(learned, "ROUNDS", 60)
    memory = learned.Memory(tmp_path_factory.mktemp("laering"))
    assert memory.learn() is None  # Ingenting å lære av ennå.
    for seed in range(learned.LINES):
        memory.add(lesson(seed))
    assert memory.learn() is not None
    yield memory
    patch.undo()


def test_it_follows_an_edge_it_has_not_seen(memory):
    way = learned.suggest(memory.ready(), picture(99, slope=0.1), line(0.1, 40, 60))
    assert way[-1][1] > 70
    assert all(abs(x - 100 - 0.1 * y) < 1 for x, y in way)


def test_nothing_is_suggested_without_an_edge(memory):
    flat = Picture(np.full((500, 500, 3), 90, np.uint8), 0, 200, 0.4)
    sure = learned.way(memory.ready(), learned.Place(flat, line(0, 40, 60)))
    clear = learned.way(memory.ready(), learned.Place(picture(99), line(0, 40, 60)))
    assert sure is None or len(sure) < len(clear)


def test_a_worse_net_is_not_used(memory, monkeypatch):
    before = memory.net_file.read_bytes()
    good = memory.ready()
    worse = learned.Net(good.middle, good.scale, [-weight for weight in good.weights], good.biases)
    monkeypatch.setattr(learned, "train", lambda *_: worse)
    assert memory.learn().loss(memory.read()[1]) == pytest.approx(good.loss(memory.read()[1]))
    assert memory.net_file.read_bytes() == before


def test_stopping_keeps_the_net_from_before(memory):
    before = memory.net_file.read_bytes()
    assert memory.learn(lambda: True) is not None
    assert memory.net_file.read_bytes() == before


def test_damaged_files_are_skipped(memory, tmp_path):
    (tmp_path / "linje-000001.npz").write_bytes(b"halv fil")
    (tmp_path / "nett.npz").write_bytes(b"PK\x03\x04 halv")
    other = learned.Memory(tmp_path)
    assert other.ready() is None
    assert other.read()[2:] == (0, 0)
    other.add(lesson(1))
    assert other.read()[2] == 1


def test_a_removed_place_teaches_nothing():
    photo, drawn = picture(), line(0, 30, 60, 100)
    assert learned.examples([([(110.0, 30.0), (110.0, 60.0)], photo)], drawn) is None
    assert learned.examples([(drawn[:2], photo)], drawn).right.any(axis=1).all()


def test_the_picture_is_cropped_only_when_it_is_whole():
    photo = picture()
    part = learned.crop(photo, line(0, 40, 60))
    assert part.pixels.shape[0] < 200
    x, y = np.array([95.0, 105.0]), np.array([50.0, 55.0])
    assert (part.sample(x, y) == photo.sample(x, y)).all()
    assert learned.crop(photo, line(0, 5, 30)) is None
