"""Formspråket læres av oppdiktede grenser. Ekte AR5-data skal ikke ligge i repoet."""

import pytest

np = pytest.importorskip("numpy")

from ardig.habits import draw_like, learn  # noqa: E402


def circle(step, radius=30.0, length=40.0):
    angle = np.arange(0, length + step / 2, step) / radius
    return np.column_stack([radius * np.cos(angle), radius * np.sin(angle)])


def spacing(line):
    return np.hypot(*np.diff(np.asarray(line), axis=0).T)


@pytest.mark.parametrize("step", [3.0, 8.0])
def test_points_are_set_as_far_apart_as_in_the_boundaries(step):
    style = learn([circle(step, length=step * 200)])
    path = circle(0.4)
    drawn = draw_like([tuple(p) for p in path], style)
    assert (drawn[0], drawn[-1]) == (tuple(path[0]), tuple(path[-1]))
    assert np.median(spacing(drawn)) == pytest.approx(step, rel=0.35)


def test_a_corner_is_kept():
    style = learn([circle(10, radius=300, length=2000)])
    path = [(x, 0.0) for x in np.arange(0, 20.1, 0.4)] + [(20.0, y) for y in np.arange(0.4, 20.1, 0.4)]
    drawn = draw_like(path, style)
    assert min(np.hypot(x - 20, y) for x, y in drawn) < 2


def test_too_little_to_learn_from():
    assert learn([circle(5)]) is None
