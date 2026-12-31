"""Trekkene fra bildemodellen, med oppdiktede trekk, så modellen selv ikke trengs."""

import pytest

np = pytest.importorskip("numpy")

from ardig import patterns  # noqa: E402
from ardig.edges import Picture, ahead, blend  # noqa: E402

LINE = [(60.0, 40.0), (60.0, 60.0)]


def picture():
    """Et bilde uten forskjell i farge mellom øst og vest."""
    return Picture(np.full((301, 301, 3), 90, np.uint8), 0, 120, 0.4)


def traits(edge=60.0):
    """Trekk som skifter ved ``edge`` meter øst."""
    values = np.random.default_rng(1).normal(0, 2, (30, 30, 4)).astype(np.float32)
    values[..., 0] += np.where((np.arange(30) + 0.5) * 4 < edge, -60, 60)
    return patterns.Traits(values, 0, 120)


def test_the_traits_give_a_suggestion_where_the_colors_do_not():
    assert ahead(picture(), LINE) == []
    line = ahead(picture(), LINE, None, traits())
    assert line[-1][1] > 80
    assert all(abs(x - 60) < 2 for x, _ in line)


def test_traits_without_a_change_give_nothing():
    assert ahead(picture(), LINE, None, traits(edge=-1)) == []


def test_places_between_the_cells_are_blended():
    values = np.array([[[0.0], [10.0]], [[20.0], [30.0]]])
    found = blend(values, np.array([0.0, 0.5, 5.0]), np.array([0.0, 0.5, -3.0]))
    assert found[:, 0].tolist() == [0, 15, 10]


def test_the_traits_that_vary_most_are_kept():
    answer = np.random.default_rng(1).normal(0, 0.1, (900, 50))
    answer[:, 7] += np.repeat([-5, 5], 450)
    kept = patterns.reduce(answer)
    assert kept.shape == (30, 30, patterns.TRAITS)
    assert abs(kept[0, 0, 0] - kept[-1, -1, 0]) == pytest.approx(10, abs=1)


def test_the_model_sees_the_area_around_the_place():
    class Session:
        def run(self, _names, given):
            self.given = given["pixel_values"]
            side = patterns.PIXELS // patterns.CELL
            return [np.random.default_rng(1).normal(size=(1, side * side + 1, 384))]

    model = patterns.Model.__new__(patterns.Model)
    model._session = Session()
    image = picture()
    image.pixels[:, :150] = 0  # Vest for 60 m.
    found = model.look(image, (60.0, 60.0))
    seen = model._session.given
    assert seen.shape == (1, 3, patterns.PIXELS, patterns.PIXELS)
    assert seen[0, 0, 200, 100] < seen[0, 0, 200, 300]
    assert (found.left, found.top) == (0, 120)


def test_another_file_is_not_genuine():
    assert not patterns.genuine(b"noe annet")
