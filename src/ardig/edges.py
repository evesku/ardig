"""En linje som følger den synlige kanten i et bilde.

Metoden er vanlig bildebehandling: linjen legges der fargen skifter mest.
``follow_edge`` går mellom steder brukeren har klikket, og ``ahead`` foreslår hvordan
en påbegynt linje går videre. ``ahead`` kan også få trekk fra en bildemodell, se
``patterns``. Krever numpy, som følger med QGIS.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, NamedTuple

import numpy as np

from .habits import Style, draw_like

if TYPE_CHECKING:
    from .patterns import Traits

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
AHEAD = 60.0
"""Hvor langt framover et forslag kan gå, i meter."""
BEHIND = 30.0
"""Hvor mye av slutten på linjen som viser hvilken kant som følges, i meter."""
SHORTEST = 4.0
"""Den korteste linjen det foreslås noe etter, og det korteste forslaget, i meter."""
SIGHT = 16.0
"""Så langt framover ses det for hver etappe av forslaget, i meter."""
STAGE = 4.0
"""Så mye av det beholdes før det ses på nytt i den nye retningen, i meter."""
WIDTH = 8.0
"""Hvor langt til siden kanten letes etter i hver etappe, i meter."""
HEADING = 8.0
"""Retningen måles over så mye av slutten på linjen, i meter."""
STRIDE = 4
"""Mellom hvert sted forslaget kan endre retning, i steg."""
TURN = 1.0
"""Prisen for å endre retning. Å gå på skrå koster ingenting, så slake svinger følges."""
DOUBTFUL = 0.7
"""Prisen på kanten bak og kanten framover til sammen. Over dette stopper forslaget. 0 er en tydelig kant."""
DOUBTFUL_TRAITS = 0.5
"""Det samme når en bildemodell er med. Den ser kanter overalt, så den må være sikrere."""
LOST = 0.5
"""Steder på enden av forslaget med høyere pris enn dette kuttes. Der er det ingen kant."""
UNSURE = 2.0
"""Så mange meter kuttes av enden på et forslag. Der er kanten dårligst bestemt."""
EVEN = 5.0
"""Forslaget glattes over så mange meter."""
APART = 1.0
"""Avstanden mellom stedene et punkt kan settes på, i meter."""


class Picture(NamedTuple):
    """Et bilde i minnet, med nord opp."""

    pixels: np.ndarray
    """Rad, kolonne og farge. Er det en fjerde farge, er den 0 der bildet mangler."""
    left: float
    top: float
    resolution: float

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Fargene på stedene. Utenfor bildet brukes den nærmeste pikselen."""
        rows, columns = self.pixels.shape[:2]
        column = np.clip((x - self.left) / self.resolution, 0, columns - 1).astype(int)
        row = np.clip((self.top - y) / self.resolution, 0, rows - 1).astype(int)
        return self.pixels[row, column, :3].astype(np.float32)

    def missing(self) -> np.ndarray | None:
        """Pikslene som mangler, eller None når bildet er helt."""
        return self.pixels[..., 3] == 0 if self.pixels.shape[2] == 4 else None

    def covers(self, place: Sequence[float], margin: float) -> bool:
        """Om bildet dekker stedet, og så mange meter rundt det."""
        rows, columns = self.pixels.shape[:2]
        x, y = place[0] - self.left, self.top - place[1]
        return (
            margin <= x <= columns * self.resolution - margin and margin <= y <= rows * self.resolution - margin
        )


def blend(values: np.ndarray, column: np.ndarray, row: np.ndarray) -> np.ndarray:
    """Verdiene på steder mellom rutene, jevnet mellom de fire nærmeste. Utenfor brukes den nærmeste."""
    rows, columns = values.shape[:2]
    column, row = np.clip(column, 0, columns - 1), np.clip(row, 0, rows - 1)
    left, top = np.minimum(column.astype(int), columns - 2), np.minimum(row.astype(int), rows - 2)
    across, down = ((at - low).astype(np.float32)[..., None] for at, low in ((column, left), (row, top)))
    upper = values[top, left] * (1 - across) + values[top, left + 1] * across
    lower = values[top + 1, left] * (1 - across) + values[top + 1, left + 1] * across
    return upper * (1 - down) + lower * down


class Likeness(NamedTuple):
    """Hvor mye stedene i et bilde ligner på hver side av linjen: 1 som venstre, og -1 som høyre."""

    picture: Picture
    traits: Traits | None
    middle: np.ndarray
    scale: np.ndarray

    def sample(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        result = self.of(_look(self.picture, self.traits, x, y))
        missing = self.picture.missing()
        if missing is not None:
            # Ligner ikke på noen av sidene, så forslaget stopper der.
            result[self.picture._replace(pixels=missing[..., None]).sample(x, y)[..., 0] > 0] = 0
        return result

    def of(self, looks: np.ndarray) -> np.ndarray:
        # Skygger og hus skal ikke veie mer enn flere vanlige piksler.
        return np.clip((looks - self.middle) @ self.scale, -2, 2)[..., None]


def _look(picture: Picture, traits: Traits | None, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Fargene på stedene, og trekkene fra bildemodellen når de er med."""
    colors = picture.sample(x, y)
    return colors if traits is None else np.concatenate([colors, traits.sample(x, y)], axis=-1)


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


def ahead(
    picture: Picture, line: Sequence[XY], style: Style | None = None, traits: Traits | None = None
) -> list[XY]:
    """Forslag til hvordan linjen går videre, uten stedet den slutter nå. Tom når kanten ikke er tydelig.

    Slutten på linjen viser hvordan det ser ut på hver side av kanten. Så følges
    skillet mellom de to en etappe om gangen, og hver etappe ser i retningen den
    forrige endte i. Med ``style`` settes punktene slik de vanligvis settes der,
    ellers så få som mulig. Med ``traits`` brukes også det en bildemodell ser.
    """
    tail = _every(line, RESOLUTION, BEHIND)
    if len(tail) * RESOLUTION < SHORTEST:
        return []
    edge = _learn(picture, tail, traits)
    if edge is None:
        return []
    likeness, aside, behind = edge
    doubtful = DOUBTFUL if traits is None else DOUBTFUL_TRAITS
    band = round(BAND / RESOLUTION)
    reach = round(WIDTH / RESOLUTION)
    stage = round(STAGE / RESOLUTION)
    heading = round(HEADING / RESOLUTION)
    steps = np.arange(round(SIGHT / RESOLUTION) + 1) * RESOLUTION
    offsets = np.arange(-reach - band, reach + band + 1) * RESOLUTION
    # Den første etappen begynner på kanten, som kan ligge litt til siden for linjen.
    path, paid, center = tail, [], reach + aside
    while (len(path) - len(tail)) * RESOLUTION < AHEAD:
        forward = _direction(path[-heading - 1 :])
        side = np.array([-forward[1], forward[0]])
        places = path[-1] + forward * steps[:, None] + side * offsets[:, None, None]
        strip = likeness.sample(places[..., 0], places[..., 1])
        cost = _doubt(*_sides(_smooth(strip, band // 2), band))
        start = np.full(len(cost), 1e6)
        start[center - 1 : center + 2] = 1, 0, 1
        rows = _steady_path(cost, start + cost[:, 0])
        price = cost[rows, np.arange(len(rows))]
        if behind + price[: 2 * stage + 1].mean() > doubtful:
            break
        path = np.vstack([path, places[rows + band, np.arange(len(rows))][1 : stage + 1]])
        paid.extend(price[1 : stage + 1])
        center = reach
        if not picture.covers(path[-1], SHORTEST):
            break
    sure = np.flatnonzero(np.array(paid) <= LOST)
    if not len(sure):
        return []
    found = path[len(tail) - 1 : len(tail) + int(sure[-1]) + 1 - round(UNSURE / RESOLUTION)]
    if len(found) * RESOLUTION <= SHORTEST:
        return []
    # Linjen holder den avstanden til kanten som brukeren har valgt.
    along = _even(np.gradient(found[1:], axis=0))
    along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
    found[1:] -= np.stack([-along[:, 1], along[:, 0]], axis=1) * aside * RESOLUTION
    smooth = _even(found)
    fade = np.clip(1 - np.arange(len(found)) * RESOLUTION / EVEN, 0, 1)
    smooth += (found[0] - smooth[0]) * fade[:, None]
    if style:
        before = tuple(np.asarray(line[-2], dtype=float).tolist())
        return draw_like([tuple(place) for place in _every(smooth, APART).tolist()], style, before)[1:]
    return simplify(smooth, TOLERANCE)[1:]


def _every(line: Sequence[XY] | np.ndarray, step: float, length: float = np.inf) -> np.ndarray:
    """Steder langs slutten av linjen med samme avstand, og det siste punktet til slutt."""
    points = np.asarray(line, dtype=float)
    lengths = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(points, axis=0).T))])
    total = float(lengths[-1])
    at = np.arange(total, max(total - length, 0.0), -step)[::-1]
    if length == np.inf:
        at[:1] = 0  # Også det første punktet er med.
    return np.stack([np.interp(at, lengths, points[:, i]) for i in (0, 1)], axis=1)


def _direction(places: np.ndarray) -> np.ndarray:
    """Retningen stedene går i, som en vektor med lengde 1."""
    count = np.arange(len(places)) - (len(places) - 1) / 2
    forward = count @ places
    return forward / max(float(np.hypot(*forward)), 1e-9)


def _learn(picture: Picture, tail: np.ndarray, traits: Traits | None) -> tuple[Likeness, int, float] | None:
    """Skillet mellom de to sidene av linjen, eller None når de er for like.

    Gir likheten med hver side, hvor mange steg til venstre for linjen kanten
    ligger, og prisen for å følge kanten langs linjen. Fargene og trekkene veies
    etter hvor godt de skiller sidene (lineær diskriminantanalyse).
    """
    along = np.gradient(tail, axis=0)
    along /= np.maximum(np.hypot(*along.T), 1e-9)[:, None]
    normal = np.stack([-along[:, 1], along[:, 0]], axis=1)
    band = round(BAND / RESOLUTION)
    across = np.arange(-SLACK - band, SLACK + band + 1) * RESOLUTION
    places = tail + normal * across[:, None, None]
    looks = _look(picture, traits, places[..., 0], places[..., 1]).astype(float)
    best = 0.0
    for shift in range(2 * SLACK + 1):
        right, left = (
            looks[first : first + band].reshape(-1, looks.shape[-1]) for first in (shift, shift + band + 1)
        )
        change = left.mean(axis=0) - right.mean(axis=0)
        if np.linalg.norm(change) < WEAKEST:
            continue
        # Tillegget gjør at en farge eller et trekk som nesten ikke varierer, ikke bestemmer alt.
        varies = (np.cov(left.T) + np.cov(right.T)) / 2
        varies += np.eye(len(varies)) * (0.05 * np.trace(varies) / len(varies) + 4)
        weights = np.linalg.solve(varies, change)
        strength = float(change @ weights)
        if strength > best:
            best, scale = strength, weights * 2 / strength
            middle = (left.mean(axis=0) + right.mean(axis=0)) / 2
    if not best:
        return None

    missing = picture.missing()
    if missing is not None:
        if (picture._replace(pixels=missing[..., None]).sample(places[..., 0], places[..., 1]) > 0).any():
            return None
    likeness = Likeness(picture, traits, middle.astype(np.float32), scale.astype(np.float32))
    # Stedet kanten ligger, måles på samme måte som langs forslaget.
    prices = _doubt(*_sides(likeness.of(looks.astype(np.float32)), band)).mean(axis=1)
    chosen = int(prices.argmin())
    return likeness, chosen - SLACK, float(prices[chosen])


def _doubt(right: np.ndarray, left: np.ndarray) -> np.ndarray:
    """Prisen for å gå hvert sted: 0 der sidene er som langs linjen, 1 der de ikke er."""
    right, left = right[..., 0], left[..., 0]
    unlike = (np.abs(left - 1) + np.abs(right + 1)) / 4
    return (1 - np.clip((left - right) / 2, 0, 1) + np.clip(unlike, 0, 1)) / 2


def _steady_path(cost: np.ndarray, start: np.ndarray) -> np.ndarray:
    """Raden i hver kolonne på den billigste veien, der det koster å endre retning."""
    rows, moves = np.arange(len(cost)), np.arange(-STRIDE, STRIDE + 1)
    count = (cost.shape[1] - 1) // STRIDE
    turning = TURN * (moves[:, None] - moves) ** 2
    came = rows - moves[:, None]
    outside = (came < 0) | (came >= len(rows))
    came = np.clip(came, 0, len(rows) - 1)
    part = np.arange(1, STRIDE + 1)
    between = np.clip(came[..., None] + np.rint(moves[:, None] * part / STRIDE).astype(int)[:, None], 0, len(rows) - 1)
    best, before = start + TURN * moves[:, None] ** 2, []
    """Prisen for å gå videre fra hver rad med hvert skritt."""
    for stride in range(count):
        reached = np.take_along_axis(best, came, 1) + cost[between, stride * STRIDE + part].sum(axis=2)
        reached[outside] = 1e6
        options = reached[:, None] + turning[..., None]
        before.append(options.argmin(axis=0))
        best = options.min(axis=0)
    move, row = np.unravel_index(int(reached.argmin()), reached.shape)
    path = [np.array([row])]
    for stride in range(count - 1, -1, -1):
        step = moves[move]
        row = row - step
        path.append(row + np.rint(step * np.arange(STRIDE) / STRIDE).astype(int))
        if stride:
            move = before[stride - 1][move, row]
    return np.concatenate(path[::-1])


def _even(places: np.ndarray) -> np.ndarray:
    """Gjennomsnittet langs linjen, så småhopp og trappetrinn forsvinner."""
    half = min(int(EVEN / RESOLUTION) // 2, len(places) - 1)
    padded = np.pad(places, ((half + 1, half), (0, 0)), mode="reflect", reflect_type="odd")
    total = np.cumsum(padded - padded[0], axis=0)
    return (total[2 * half + 1 :] - total[: -2 * half - 1]) / (2 * half + 1) + padded[0]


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
