"""Skygger i et syntetisk bilde. Ekte flybilder skal ikke ligge i repoet."""

import pytest

np = pytest.importorskip("numpy")

from ardig.edges import RESOLUTION, Picture, choices, choices_in_shade  # noqa: E402
from ardig.shadows import lighten  # noqa: E402

SIZE = int(100 / RESOLUTION)
LINE = [(50.0, 5.0), (50.0, 15.0), (50.0, 25.0)]


def _linear(values):
    values = np.asarray(values, dtype=float) / 255
    return np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)


def _colors(linear):
    values = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    return np.clip(values * 255 + 0.5, 0, 255).astype(np.uint8)


def picture(shaded=False):
    """100 x 100 m med en kant rett nordover. Skyggen ligger tvers over den, fra 45 til 80 m nord."""
    east = np.arange(SIZE) * RESOLUTION
    north = 100 - np.arange(SIZE) * RESOLUTION
    pixels = np.where((east < 50)[None, :, None], (110, 140, 80), (190, 180, 150)) * np.ones((SIZE, 1, 1))
    pixels = np.clip(pixels + np.random.default_rng(1).normal(0, 8, pixels.shape), 0, 255)
    linear = _linear(pixels)
    if shaded:
        inside = (north > 45) & (north < 80)
        cast = inside[:, None] & ((east > 25) & (east < 75))[None, :]
        linear[cast] /= (6.0, 5.0, 3.0)  # Skyggen er blåere enn sola.
    return Picture(_colors(linear), 0.0, 100.0, RESOLUTION)


def test_shadows_are_lifted_to_about_the_level_of_the_sun():
    sunny, dark = picture(), picture(shaded=True)
    lifted = lighten(dark)
    shade, sun = (slice(100, 125), slice(70, 110)), (slice(210, 240), slice(70, 110))
    assert dark.pixels[shade].mean() < 0.5 * sunny.pixels[shade].mean()
    assert np.abs(lifted.pixels[shade].mean((0, 1)) - sunny.pixels[shade].mean((0, 1))).max() < 25
    assert np.abs(lifted.pixels[sun].astype(int) - dark.pixels[sun]).max() <= 2


def test_a_picture_without_shadows_is_left_alone():
    assert lighten(picture()) is None


def test_missing_parts_of_the_picture_stay_missing():
    dark = picture(shaded=True)
    alpha = np.full((SIZE, SIZE, 1), 255, np.uint8)
    alpha[:20] = 0
    holed = dark._replace(pixels=np.concatenate([dark.pixels, alpha], axis=-1))
    assert (lighten(holed).pixels[..., 3] == alpha[..., 0]).all()


def test_the_suggestion_goes_on_through_a_shadow():
    dark = picture(shaded=True)
    found, shaded = choices_in_shade(dark, lighten(dark), LINE)
    assert shaded
    assert found[0][-1][1] > 60
    assert max(abs(x - 50) for x, _ in found[0]) < 1.5


def test_the_suggestion_is_as_before_away_from_shadows():
    sunny = picture()
    assert choices_in_shade(sunny, lighten(sunny), LINE) == (choices(sunny, LINE), False)
