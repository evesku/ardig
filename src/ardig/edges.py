"""En linje som følger den synlige kanten i et bilde.

Metoden er vanlig bildebehandling, uten KI-modell: linjen legges der fargen skifter
mest. ``follow_edge`` går mellom steder brukeren har klikket, og ``ahead`` foreslår
hvordan en påbegynt linje går videre. Krever numpy, som følger med QGIS.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from .habits import Style, draw_like

XY = tuple[float, float]

RESOLUTION = 0.4
"""Meter per piksel i bildet som hentes, og mellom stedene som prøves."""
REACH = 25.0
"""Hvor langt fra den rette linjen mellom to klikk kanten kan ligge, i meter."""
BULGE = 0.2
"""Hvor langt fra den rette linjen kanten kan ligge, som del av lengden mellom klikkene."""
SLACK = 3
"""Hvor mange steg et klikk kan bomme på kanten."""
BAND = 1.6
"""Hvor bredt belte som sammenlignes på hver side av kanten, i meter."""
STEEPEST = 1
"""Hvor mange steg linjen kan flytte seg sidelengs for hvert steg framover."""
BEND = 0.8
"""Prisen for å flytte seg ett steg sidelengs. En tydelig kant gir 1 for hvert steg."""
WEAKEST = 12.0
"""Minste fargeforskjell over kanten, fra 0 til 255. Under dette blir linjen rett."""
TOLERANCE = 0.5
"""Hvor mye linjen kan endres når overflødige punkt fjernes, i meter."""
AHEAD = 40.0
"""Hvor langt framover et forslag kan gå, i meter."""
WIDTH = 20.0
"""Hvor langt til siden for retningen forslaget kan svinge, i meter."""
TAIL = 20.0
"""Hvor mye av slutten på linjen som viser hvilken kant som følges, i meter."""
HEADING = 10.0
"""Retningen måles fra stedet så langt tilbake på linjen, i meter."""
DOUBTFUL = 0.45
"""Over denne prisen, i snitt over noen meter, stopper forslaget. 0 er en tydelig kant, 1 ingen."""
MEMORY = 4.0
"""Så mange meter snittet tas over, og det korteste forslaget, i meter."""
STEADY = 2.0
"""Som ``BEND``, for forslaget. Det koster mer, så linjen ikke hopper mellom kanter tett i tett."""
UNSURE = 3.0
"""Så mange meter kuttes av enden på et forslag. Der er kanten dårligst bestemt."""
EVEN = 5.0
"""Forslaget glattes over så mange meter."""


class Picture(NamedTuple):
    """Et bilde i minnet, med nord opp."""

    pixels: np.ndarray
    """Rad, kolonne og farge."""
    left: float
    top: float
    resolution: float

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Fargene på stedene. Utenfor bildet brukes den nærmeste pikselen."""
        rows, columns = self.pixels.shape[:2]
        column = np.clip((x - self.left) / self.resolution, 0, columns - 1).astype(int)
        row = np.clip((self.top - y) / self.resolution, 0, rows - 1).astype(int)
        return self.pixels[row, column, :3].astype(np.float32)


def follow_edge(picture: Picture, clicks: Sequence[XY]) -> list[XY]:
    """Linjen gjennom klikkene, lagt langs kanten der den er tydelig."""
    line = [clicks[0]]
    for start, end in zip(clicks, clicks[1:]):
        line += simplify(_between(picture, start, end), TOLERANCE)[1:]
    return line


def _between(picture: Picture, start: XY, end: XY) -> list[XY]:
    """Følg kanten fra et klikk til det neste.

    Bildet rettes ut til en stripe langs den rette linjen. Hver kolonne er et steg
    framover, og hver rad er en avstand til siden.
    """
    a, b = np.array(start), np.array(end)
    length = float(np.hypot(*(b - a)))
    steps = int(length / RESOLUTION)
    if steps < 8:
        return [start, end]
    reach = int(min(REACH, length * BULGE) / RESOLUTION)
    band = round(BAND / RESOLUTION)
    forward = (b - a) / length
    side = np.array([-forward[1], forward[0]])
    along = np.linspace(0, length, steps + 1)
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    x = a[0] + forward[0] * along + side[0] * offsets[:, None]
    y = a[1] + forward[1] * along + side[1] * offsets[:, None]
    below, above = _sides(_smooth(picture.sample(x, y), band), band)
    contrast = above - below
    # Klikkene viser hvilken overgang som skal følges, også når en annen er skarpere.
    near = slice(reach - SLACK, reach + SLACK + 1)
    ends = [(near.start + int(np.linalg.norm(contrast[near, c], axis=1).argmax()), c) for c in (0, steps)]
    change = np.mean([contrast[end] for end in ends], axis=0)
    strength = float(np.linalg.norm(change))
    if strength < WEAKEST:
        return [start, end]
    wanted = [np.mean([colors[end] for end in ends], axis=0) for colors in (below, above)]
    path = _best_path(_cost(below, above, wanted, change))
    places = a + forward * along[:, None] + side * ((path - reach) * RESOLUTION)[:, None]
    return [start, *map(tuple, places[1:-1].tolist()), end]


def ahead(picture: Picture, line: Sequence[XY], style: Style | None = None) -> list[XY]:
    """Forslag til hvordan linjen går videre, uten stedet den slutter nå. Tom når kanten ikke er tydelig.

    Med ``style`` settes punktene slik de vanligvis settes der, ellers så få som mulig.
    """
    points = np.asarray(line, dtype=float)
    lengths = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    total = float(lengths[-1])
    if total < MEMORY:
        return []

    def at(distance: np.ndarray) -> np.ndarray:
        return np.stack([np.interp(distance, lengths, points[:, i]) for i in (0, 1)], axis=-1)

    last = points[-1]
    forward = last - at(np.array(max(total - HEADING, 0.0)))
    if np.hypot(*forward) < 1:
        return []
    forward = forward / np.hypot(*forward)
    band = round(BAND / RESOLUTION)

    # Fargene på hver side av slutten av linjen, slik den er tegnet.
    tail = at(np.arange(max(total - TAIL, 0.0), total, RESOLUTION))
    along = np.diff(np.concatenate([tail, last[None]]), axis=0)
    along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
    normal = np.stack([-along[:, 1], along[:, 0]], axis=1)
    across = np.arange(-SLACK - band, SLACK + band + 1) * RESOLUTION
    places = tail + normal * across[:, None, None]
    below, above = _sides(picture.sample(places[..., 0], places[..., 1]), band)
    below, above = below.mean(axis=1), above.mean(axis=1)
    clicked = int(np.linalg.norm(above - below, axis=1).argmax())
    change = above[clicked] - below[clicked]
    if np.linalg.norm(change) < WEAKEST:
        return []

    side = np.array([-forward[1], forward[0]])
    steps = np.arange(int(AHEAD / RESOLUTION) + 1) * RESOLUTION
    reach = round(WIDTH / RESOLUTION)
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    places = last + forward * steps[:, None] + side * offsets[:, None, None]
    colors = _sides(_smooth(picture.sample(places[..., 0], places[..., 1]), band), band)
    cost = _cost(*colors, (below[clicked], above[clicked]), change)

    # Kanten kan ligge litt til siden for det siste klikket.
    start = np.full(len(cost), 1e9)
    start[reach - SLACK : reach + SLACK + 1] = STEADY * np.abs(np.arange(-SLACK, SLACK + 1))
    best, chosen = _spread(cost, start + cost[:, 0], STEADY)
    path = _back(chosen, int(best.argmin()))

    # Der kanten tar slutt eller svinger brått, stopper forslaget.
    window = int(MEMORY / RESOLUTION)
    paid = cost[path, np.arange(len(path))]
    doubtful = np.flatnonzero(np.convolve(paid, np.ones(window) / window, "valid") > DOUBTFUL)
    end = len(path)
    if len(doubtful):
        first = int(doubtful[0])
        sure = np.flatnonzero(paid[first : first + window] > DOUBTFUL)
        end = first + int(sure[0]) if len(sure) else first
    end -= int(UNSURE / RESOLUTION)
    if end <= window:
        return []
    aside = _even((path[:end] - reach) * RESOLUTION)
    found = last + forward * steps[1:end, None] + side * aside[1:, None]
    places = [tuple(last.tolist()), *map(tuple, found.tolist())]
    if style:
        return draw_like(places, style, points[-2])[1:]
    return simplify(places, TOLERANCE)[1:]


def _even(aside: np.ndarray) -> np.ndarray:
    """Avstanden til siden uten småhopp, og glidende fra 0 der linjen slutter nå."""
    half = int(EVEN / RESOLUTION) // 2
    # Medianen fjerner hakkene, og snittet etterpå runder av trappetrinnene.
    for middle in (np.median, np.mean):
        padded = np.pad(aside, half, mode="reflect", reflect_type="odd")
        aside = middle(np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1), axis=1)
    return aside - aside[0] * np.clip(1 - np.arange(len(aside)) / (2 * half), 0, 1)


def _sides(strip: np.ndarray, band: int) -> tuple[np.ndarray, np.ndarray]:
    """Middelfargen i beltet på hver side av alle stedene i stripen, på tvers av den første aksen."""
    total = np.cumsum(np.pad(strip, ((1, 0), (0, 0), (0, 0))), axis=0, dtype=np.float64)
    means = (total[band:] - total[:-band]) / band
    return means[:-band], means[band:]


def _cost(below, above, wanted, change) -> np.ndarray:
    """Prisen for å gå hvert sted: 0 der kanten er lik den som følges, 1 der den ikke er."""
    strength = float(np.linalg.norm(change))
    unlike = sum(np.linalg.norm(colors - color, axis=2) for colors, color in zip((below, above), wanted))
    weak = 1 - np.clip((above - below) @ change / strength**2, 0, 1)
    return (weak + np.clip(unlike / (2 * strength), 0, 1)) / 2


def _smooth(strip: np.ndarray, width: int) -> np.ndarray:
    """Gjennomsnittet langs stripen, så enkelttrær og striper betyr mindre."""
    padded = np.pad(strip, ((0, 0), (width + 1, width), (0, 0)), mode="edge")
    total = np.cumsum(padded, axis=1, dtype=np.float64)
    return (total[:, 2 * width + 1 :] - total[:, : -2 * width - 1]) / (2 * width + 1)


def _best_path(cost: np.ndarray) -> np.ndarray:
    """Den billigste raden for hver kolonne, fra midten i den første til midten i den siste."""
    rows = len(cost)
    middle, big = rows // 2, 1e9
    start = np.full(rows, big)
    start[middle] = 0
    _, chosen = _spread(cost, start)
    return _back(chosen, middle)


def _spread(cost: np.ndarray, best: np.ndarray, bend: float = BEND) -> tuple[np.ndarray, np.ndarray]:
    """Prisen for å nå hver rad i den siste kolonnen, fra prisene i den første, og veien dit."""
    rows, columns = cost.shape
    moves = range(-STEEPEST, STEEPEST + 1)
    chosen = np.zeros((columns, rows), dtype=np.int8)
    for column in range(1, columns):
        padded = np.pad(best, STEEPEST, constant_values=1e9)
        options = np.stack([padded[STEEPEST + m : STEEPEST + m + rows] + bend * abs(m) for m in moves])
        pick = options.argmin(axis=0)
        chosen[column] = pick - STEEPEST
        best = options[pick, np.arange(rows)] + cost[:, column]
    return best, chosen


def _back(chosen: np.ndarray, last: int) -> np.ndarray:
    """Raden i hver kolonne på veien som ender i ``last``."""
    path = np.empty(len(chosen), dtype=int)
    path[-1] = last
    for column in range(len(chosen) - 1, 0, -1):
        path[column - 1] = path[column] + chosen[column, path[column]]
    return path


def simplify(line: Sequence[XY], tolerance: float) -> list[XY]:
    """Fjern punkt som ligger nærmere enn ``tolerance`` fra linjen uten dem (Douglas-Peucker)."""
    points = np.asarray(line, dtype=float)
    keep, waiting = {0, len(points) - 1}, [(0, len(points) - 1)]
    while waiting:
        first, last = waiting.pop()
        if last - first < 2:
            continue
        away = distance(points[first + 1 : last], points[[first, last]])
        worst = int(away.argmax())
        if away[worst] > tolerance:
            middle = first + 1 + worst
            keep.add(middle)
            waiting += [(first, middle), (middle, last)]
    return [tuple(points[i].tolist()) for i in sorted(keep)]


def distance(places: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Avstanden fra hvert sted til nærmeste sted på linjen."""
    a, step = line[:-1], np.diff(line, axis=0)
    square = np.maximum((step**2).sum(axis=1), 1e-12)
    along = np.clip(((places[:, None] - a) * step).sum(axis=2) / square, 0, 1)
    return np.linalg.norm(places[:, None] - (a + along[:, :, None] * step), axis=2).min(axis=1)
