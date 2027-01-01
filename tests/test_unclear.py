"""Forslag ved utydelige kanter."""

import pytest

np = pytest.importorskip("numpy")

from ardig.edges import Picture, choices, unclear_choice  # noqa: E402


def test_a_weak_edge_is_only_proposed_when_asked_for():
    columns, rows = 250, 100
    noise = np.random.default_rng(1).normal(0, 4, (rows, columns, 3))
    side = np.where(np.arange(rows) * 0.4 < 20, 1, -1)[:, None, None]
    weak = Picture(np.clip(120 + noise + 2.5 * side, 0, 255).astype(np.uint8), 0.0, 40.0, 0.4)
    line = [(5.0, 20.0), (25.0, 20.0)]
    assert choices(weak, line) == []
    assert unclear_choice(weak, line)
