"""Skygger i et flybilde, løftet så forslagene kjenner igjen bakken i dem.

Det endrer bare bildet forslagene leser, ikke det brukeren ser. Bakken i skygge er
mørkere og blåere enn i sola, men ellers den samme. Forholdet mellom sol og skygge
anslås for hver farge fra piksler på hver side av skyggekantene, og skyggen ganges
opp med det. Krever numpy, som følger med QGIS.
"""

from __future__ import annotations

import numpy as np

from .edges import Picture, _around_mean

DARKEST = 0.07
"""Så lys kan en piksel høyst være og regnes som skygge, i lineært lys fra 0 til 1."""
SHARPNESS = 3.5
"""Hvor brått det skifter fra sol til skygge ved terskelen."""
FINE = 0.8
"""Hvor langt rundt hver piksel skyggen jevnes, i meter."""
EDGE = 1.6
"""Hvor langt rundt hver piksel skyggekanten rettes etter bildet, i meter."""
APARTS = (2.0, 3.2)
"""Hvor langt fra hverandre sol og skygge sammenlignes, i meter."""
GAINS = (1.5, 8.0)
"""Det minste og største skyggen ganges opp med."""
FEWEST = 200
"""Så mange par må til for å anslå forholdet mellom sol og skygge."""
LUMINANCE = (0.2126, 0.7152, 0.0722)

_LINEAR = np.where(
    np.arange(256) / 255 <= 0.04045, np.arange(256) / 255 / 12.92, ((np.arange(256) / 255 + 0.055) / 1.055) ** 2.4
).astype(np.float32)
"""Lineært lys for hver verdi i et bilde."""


def lighten(picture: Picture) -> Picture | None:
    """Bildet med skyggene løftet, eller None når det ikke er skygger å løfte."""
    linear = _LINEAR[picture.pixels[..., :3]]
    light = linear @ np.array(LUMINANCE, dtype=np.float32)
    seen = picture.missing()
    seen = np.ones(light.shape, dtype=bool) if seen is None else ~seen
    shade = _shade(light, seen, picture.resolution)
    if shade is None:
        return None
    gain = _gain(linear, shade, seen, picture.resolution)
    if gain is None:
        return None
    guide = np.log2(light + 0.004)
    guide = (guide - guide[seen].mean()) / 4
    mask = np.clip(_follow_guide(guide, shade, max(round(EDGE / picture.resolution), 1)), 0, 1)
    lifted = np.clip(linear * np.exp(mask[..., None] * np.log(gain)), 0, 1)
    colors = np.where(lifted <= 0.0031308, lifted * 12.92, 1.055 * lifted ** (1 / 2.4) - 0.055)
    pixels = picture.pixels.copy()
    pixels[..., :3] = (colors * 255 + 0.5).astype(np.uint8)
    return picture._replace(pixels=pixels)


def _shade(light: np.ndarray, seen: np.ndarray, resolution: float) -> np.ndarray | None:
    """Hvor mye hver piksel ligger i skygge, fra 0 til 1, eller None når bildet er ensfarget."""
    levels = np.log2(light + 0.002)
    counts, edges = np.histogram(levels[seen], 256)
    middle = (edges[:-1] + edges[1:]) / 2
    # Terskelen som skiller de mørke fra de lyse best (Otsu), men ikke lysere enn DARKEST.
    count, total = counts.cumsum(), (counts * middle).cumsum()
    if not count[-1] or total[-1] == 0:
        return None
    between = (total[-1] * count - total * count[-1]) ** 2 / np.maximum(count * (count[-1] - count), 1)
    threshold = min(2.0 ** middle[between.argmax()], DARKEST)
    shade = 1 / (1 + np.exp(np.clip((levels - np.log2(threshold)) * SHARPNESS, -30, 30)))
    shade[~seen] = 0
    return _around_mean(shade, max(round(FINE / resolution), 1))


def _gain(linear: np.ndarray, shade: np.ndarray, seen: np.ndarray, resolution: float) -> np.ndarray | None:
    """Forholdet mellom sol og skygge for hver farge, fra par på hver side av skyggekantene."""
    dark, light = (shade > 0.8) & seen, (shade < 0.2) & seen
    ratios = []
    for apart in APARTS:
        far = max(round(apart / resolution), 1)
        for down, across in ((0, far), (far, 0), (far, far), (far, -far)):
            for sign in (1, -1):
                shift = (sign * down, sign * across)
                pairs = dark & np.roll(light, shift, (0, 1))
                ratios.append((np.roll(linear, shift, (0, 1))[pairs] + 0.003) / (linear[pairs] + 0.003))
    ratios = np.concatenate(ratios)
    if len(ratios) < FEWEST:
        return None
    return np.clip(np.median(ratios, axis=0), *GAINS)


def _follow_guide(guide: np.ndarray, values: np.ndarray, half: int) -> np.ndarray:
    """Verdiene jevnet, men med de samme kantene som ``guide`` (et «guided filter»)."""
    mean_guide, mean_values = _around_mean(guide, half), _around_mean(values, half)
    covariance = _around_mean(guide * values, half) - mean_guide * mean_values
    slope = covariance / (_around_mean(guide * guide, half) - mean_guide**2 + 0.01)
    return _around_mean(slope, half) * guide + _around_mean(mean_values - slope * mean_guide, half)
