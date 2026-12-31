"""Formspråket i grensene som er tegnet fra før, så forslaget kan tegnes på samme måte.

Det som læres, er hvor langt det er mellom punktene og hvor mye linjen knekker i
dem, i grensene rundt stedet. Det er to fordelinger, ikke en KI-modell. Ingenting
lagres. Krever numpy.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from .sosi import Document
from .topology import CURVES

XY = tuple[float, float]

AROUND = 500.0
"""Grenser så nær stedet teller, i meter."""
ENOUGH = 150
"""Så mange linjestykker trengs for å si noe. Er det færre rundt stedet, brukes hele filen."""
STRAY = 0.5
"""Så langt fra kanten kan linjen vanligvis ligge, i meter."""
FARTHEST = 1.2
"""Lenger fra kanten enn dette går linjen aldri, i meter."""


class Style(NamedTuple):
    length: float
    """Logaritmen til den vanlige avstanden mellom to punkt."""
    spread: float
    """Hvor mye logaritmen til avstanden varierer."""
    turn: float
    """Hvor mye linjen vanligvis knekker i et punkt, i radianer."""


class Habits:
    """Grensene i et dokument, klare til å lære av."""

    def __init__(self, document: Document):
        self._document = document
        self._lines: list[np.ndarray] | None = None
        self._boxes = np.empty((0, 4))
        """Det minste rektangelet rundt hver grense, så de som er langt unna ikke må prøves."""

    def near(self, place: XY) -> Style | None:
        """Slik det er tegnet rundt stedet, eller None når filen har for lite å lære av."""
        if self._lines is None:
            document = self._document
            self._lines = [
                np.array([[float(value) for value in document.to_world(ne)][::-1] for ne in group.coordinates])
                for group in document.groups
                if group.name in CURVES and len(group.coordinates) > 1
            ]
            self._boxes = np.array([[*line.min(axis=0), *line.max(axis=0)] for line in self._lines]).reshape(-1, 4)
        low, high = self._boxes[:, :2], self._boxes[:, 2:]
        nearby = np.flatnonzero(((low - AROUND < place) & (high + AROUND > place)).all(axis=1))
        close = [self._lines[i] for i in nearby if np.abs(self._lines[i] - place).max(axis=1).min() < AROUND]
        return learn(close) or learn(self._lines)


def learn(lines: Sequence[np.ndarray]) -> Style | None:
    lengths, turns = [], []
    for line in lines:
        steps = np.diff(line, axis=0)
        steps = steps[np.hypot(*steps.T) > 0]
        lengths.append(np.hypot(*steps.T))
        turns.append(np.abs(_turn(steps[:-1], steps[1:])))
    if sum(map(len, lengths)) < ENOUGH:
        return None
    logs = np.log(np.concatenate(lengths))
    angles = np.concatenate(turns)
    if not len(angles):
        return None
    # Medianer, så noen få lange rette streker og skarpe hjørner ikke styrer.
    middle = float(np.median(logs))
    spread = 1.4826 * float(np.median(np.abs(logs - middle)))
    turn = 1.4826 * float(np.median(angles))
    return Style(middle, max(spread, 0.3), float(np.clip(turn, np.radians(5), np.radians(45))))


def draw_like(path: Sequence[XY], style: Style, before: XY | None = None) -> list[XY]:
    """Velg punktene på ``path`` slik de ville blitt satt i denne stilen.

    Det første og det siste stedet er med. ``before`` er punktet foran det første,
    så knekken der også teller. Av alle utvalgene tas det billigste, der avvik fra
    ``path``, uvanlige avstander og skarpe knekker koster.
    """
    points = np.asarray(path, dtype=float)
    count = len(points)
    if count < 3:
        return [tuple(point) for point in points.tolist()]
    spacing = float(np.hypot(*np.diff(points, axis=0).T).mean())
    cost = np.full((count, count), np.inf)
    """Prisen for den beste veien som ender med stykket fra rad til kolonne."""
    back = np.zeros((count, count), dtype=int)
    for j in range(1, count):
        for i in range(j):
            step = points[j] - points[i]
            length = float(np.hypot(*step))
            if length == 0:
                continue
            between = points[i + 1 : j] - points[i]
            along = np.clip(between @ step / length**2, 0, 1)
            away = np.hypot(*(between - along[:, None] * step).T)
            if len(away) and away.max() > FARTHEST:
                continue
            short = np.log(length) - style.length
            if j == count - 1:
                short = max(short, 0)  # Det siste stykket er bare begynt på.
            own = (away**2).sum() * spacing / STRAY**2 / 2 + (short / style.spread) ** 2 / 2
            if i == 0:
                turn = 0.0 if before is None else _turn(points[0] - before, step)
                cost[0, j] = own + (turn / style.turn) ** 2 / 2
                continue
            options = cost[:i, i] + (_turn(points[i] - points[:i], step) / style.turn) ** 2 / 2
            back[i, j] = options.argmin()
            cost[i, j] = own + options[back[i, j]]
    j = count - 1
    i = int(cost[:, j].argmin())
    if not np.isfinite(cost[i, j]):
        return [tuple(point) for point in points.tolist()]
    chosen = [j, i]
    while i > 0:
        i, j = int(back[i, j]), i
        chosen.append(i)
    return [tuple(points[k].tolist()) for k in reversed(chosen)]


def _turn(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Vinkelen fra den ene retningen til den andre, i radianer."""
    cross = first[..., 0] * second[..., 1] - first[..., 1] * second[..., 0]
    return np.arctan2(cross, (first * second).sum(axis=-1))
